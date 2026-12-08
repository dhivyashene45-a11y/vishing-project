import 'dart:async';
import 'dart:io';
import 'dart:math' as math;
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:phone_state/phone_state.dart';
import 'package:record/record.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../utils/myt_time.dart';
import 'call_interceptor_service.dart';
import 'vishing_task_handler.dart';

/// Module 2 - real-time voice analysis of an active call.
///
/// Audio path: call on speakerphone -> phone microphone -> 16 kHz PCM16 stream.
/// Every [_hopBytes] of new audio, the last [_windowBytes] (rolling 6 s) are sent to the backend.
/// Decisions use several consecutive results (CallRiskTracker), never a single one.
class CallStreamProcessor {
  static const MethodChannel _roleChannel =
      MethodChannel('com.example.vishing_shield/role');

  /// Auto-hang-up is OFF by default: a false alarm would cut off a real person.
  /// Expose this as a user setting (with explicit consent) if you want it.
  static bool autoDropEnabled = false;

  static StreamSubscription<PhoneState>? _phoneStateSubscription;
  static StreamSubscription<Uint8List>? _audioStreamSubscription;
  static AudioRecorder? _audioRecorder;
  static bool _isCallActive = false;
  static DateTime? _lastCallHandledTime;

  static const int _sampleRate = 16000;
  static const int _bytesPerSecond = _sampleRate * 2; // 16-bit mono
  static const int _windowBytes =
      6 * _bytesPerSecond; // 6 s analysed per request
  static const int _hopBytes =
      2 * _bytesPerSecond; // new request every 2 s of new audio
  static const int _maxAnalyses =
      60; // ~2 min of call audio, then stop to save battery/privacy
  static const double _silentRms =
      0.008; // quieter windows are not analysed

  /// Microphone source used during calls. Try in this order if audio is silent:
  /// voiceCommunication -> voiceRecognition -> unprocessed -> mic.
  /// Many Android 10+ devices (e.g. Samsung) give silence to all of them during a call.
  static AndroidAudioSource audioSource = AndroidAudioSource.voiceRecognition;

  /// Save what the app hears during each call as a WAV file (for collecting
  /// on-device training data). Turn OFF for normal use / privacy.
  static bool saveRecordings = false;

  /// DATA COLLECTION MODE: record the WHOLE call to a raw .pcm file (no analysis,
  /// no time limit). Used with make_session_audio.py / cut_session.py.
  /// Set to false for normal detection.
  static bool collectionMode = false;
  static const int _maxSavedBytes =
      90 * _bytesPerSecond; // keep at most 90 s per call
  static const String _recordingDir =
      '/storage/emulated/0/Android/data/com.example.vishing_shield/files/vs_recordings';

  /// Speakerphone audio cannot be judged reliably yet, so there is no AI verdict
  /// and no AI alert. Turn on only after tuning with new speaker recordings.
  static const bool speakerVerdictEnabled = false;
  static const String uncertainText =
      'Uncertain - speakerphone mode cannot reliably judge this voice; '
      'verify the caller';

  /// Settings switch "Also analyse outgoing calls". Off by default.
  static const String outgoingKey = 'analyse_outgoing_sim_calls';
  static bool _sawIncomingRing = false;

  static void initializeListener() {
    _phoneStateSubscription?.cancel();
    _phoneStateSubscription =
        PhoneState.stream.listen((PhoneState state) async {
      if (state.status == PhoneStateStatus.CALL_INCOMING) {
        _sawIncomingRing = true;
      }
      if (state.status == PhoneStateStatus.CALL_STARTED) {
        if (_isCallActive) {
          return;
        }
        if (_lastCallHandledTime != null &&
            DateTime.now().difference(_lastCallHandledTime!).inSeconds < 15) {
          return;
        }
        _isCallActive = true;
        _lastCallHandledTime = DateTime.now();

        if (Firebase.apps.isEmpty) {
          await Firebase.initializeApp();
        }
        await Future.delayed(const Duration(
            milliseconds: 700)); // let native screening write metadata

        if (collectionMode) {
          await _collectSession();
          return;
        }
        final bool incoming = _sawIncomingRing;
        final metadata = await _resolveCallerMetadata(state);
        if (!incoming) {
          final prefs = await SharedPreferences.getInstance();
          await prefs.reload(); // the switch is changed in another engine
          if (prefs.getBool(outgoingKey) != true) {
            debugPrint('[VS] outgoing call: not analysed');
            // The screening service has already logged it, if it saw the call.
            if (metadata['direction'] != 'OUTGOING') {
              await _logNotAnalysed(metadata['phoneNumber'] as String,
                  metadata['contactName'] as String);
            }
            return;
          }
        }
        await _startLiveMicrophoneAnalysis(
          metadata['phoneNumber'] as String,
          metadata['contactName'] as String,
          isSavedContact: metadata['isSavedContact'] as bool,
          verificationStatus: metadata['verificationStatus'] as int,
          direction: incoming ? 'incoming' : 'outgoing',
        );
      } else if (state.status == PhoneStateStatus.CALL_ENDED ||
          state.status == PhoneStateStatus.NOTHING) {
        _isCallActive = false;
        _sawIncomingRing = false;
        await _setSpeakerphone(false);
        await _stopAudioStream();
      }
    });
  }

  /// Caller number / contact / Android carrier verification status (0 none, 1 passed, 2 failed).
  static Future<Map<String, dynamic>> _resolveCallerMetadata(
      PhoneState state) async {
    String phoneNumber = (state.number != null && state.number!.isNotEmpty)
        ? state.number!
        : 'Unknown Number';
    String contactName = 'Unknown Caller';
    bool isSavedContact = false;
    int verificationStatus = 0;
    String direction = '';

    _preCallRisk = null;
    try {
      final Map<dynamic, dynamic>? meta =
          await _roleChannel.invokeMethod('getLatestCallMetadata');
      if (meta != null) {
        // Module 1: the screening service's pre-call risk for this call (SIM calls).
        final risk = meta['pre_call_risk'];
        if (risk is Map) {
          _preCallRisk = Map<String, dynamic>.from(risk);
        }
        final n = (meta['phone_number'] ?? '').toString();
        final c = (meta['contact_name'] ?? '').toString();
        if (n.isNotEmpty && n != 'Unknown' && n != 'Unknown Number') {
          phoneNumber = n;
        }
        if (c.isNotEmpty && c != 'Unknown Caller') {
          contactName = c;
        }
        isSavedContact = meta['is_saved_contact'] == true;
        final v = meta['caller_verification_status'];
        if (v is int) {
          verificationStatus = v;
        }
      }
    } catch (e) {
      debugPrint('Native metadata lookup fallback: $e');
    }

    try {
      final doc = await FirebaseFirestore.instance
          .collection('users')
          .doc(FirebaseAuth.instance.currentUser?.uid ?? 'signed-out')
          .collection('state')
          .doc('latest_call')
          .get();
      final data = doc.data();
      final ts = data?['timestamp'] as Timestamp?;
      if (data != null &&
          ts != null &&
          DateTime.now().difference(ts.toDate()).inSeconds <= 60) {
        final n = (data['phone_number'] ?? '').toString();
        final c = (data['contact_name'] ?? '').toString();
        if (phoneNumber == 'Unknown Number' && n.isNotEmpty && n != 'Unknown') {
          phoneNumber = n;
        }
        if (contactName == 'Unknown Caller' &&
            c.isNotEmpty &&
            c != 'Unknown Caller') {
          contactName = c;
        }
        direction = (data['direction'] ?? '').toString();
        if (data['is_saved_contact'] == true) {
          isSavedContact = true;
        }
        if (verificationStatus == 0 &&
            data['caller_verification_status'] is int) {
          verificationStatus = data['caller_verification_status'];
        }
      }
    } catch (_) {}

    if (!isSavedContact &&
        phoneNumber != 'Unknown Number' &&
        phoneNumber != 'Unknown') {
      final check = await VishingTaskHandler.checkContact(phoneNumber);
      if (check['isContact'] == true) {
        isSavedContact = true;
        contactName = check['name'].toString();
      }
    }
    return {
      'phoneNumber': phoneNumber,
      'contactName': contactName,
      'isSavedContact': isSavedContact,
      'verificationStatus': verificationStatus,
      'direction': direction,
    };
  }

  static Future<void> _setSpeakerphone(bool enable) async {
    try {
      await _roleChannel.invokeMethod('setSpeakerphoneOn', {'enable': enable});
    } catch (_) {}
  }

  /// RMS level of 16-bit little-endian PCM in [0, 1].
  static double _rms(List<int> pcm) {
    final n = pcm.length ~/ 2;
    if (n == 0) {
      return 0.0;
    }
    double sum = 0;
    for (var i = 0; i + 1 < pcm.length; i += 2) {
      int s = pcm[i] | (pcm[i + 1] << 8);
      if (s > 32767) {
        s -= 65536;
      }
      final f = s / 32768.0;
      sum += f * f;
    }
    return math.sqrt(sum / n);
  }

  static Future<void> _startLiveMicrophoneAnalysis(
    String phoneNumber,
    String contactName, {
    bool isSavedContact = false,
    int verificationStatus = 0,
    String direction = 'incoming',
  }) async {
    final tracker =
        CallRiskTracker(warnAfter: 3, dropAfter: autoDropEnabled ? 4 : 0);
    final List<int> rolling = [];
    int newBytesSinceLast = 0;
    int analyses = 0;
    int silentWindows = 0;
    int checkedWindows = 0;
    double maxRms = 0.0;
    double sumRms = 0.0;
    bool inFlight = false;
    bool finished = false;
    bool threatDetected = false;
    String latestReason = 'No voice was analysed.';
    List<String> callerFlags = [];
    final List<int> callAudio = [];
    String savedFile = '';

    try {
      if (!await Permission.microphone.isGranted) {
        debugPrint('Microphone permission not granted for ML voice stream.');
        return;
      }
      await _setSpeakerphone(true);

      _audioRecorder = AudioRecorder();
      final stream = await _audioRecorder!.startStream(RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: _sampleRate,
        numChannels: 1,
        androidConfig: AndroidRecordConfig(audioSource: audioSource),
      ));
      debugPrint('[VS] recording started, audioSource=${audioSource.name}');

      _audioStreamSubscription = stream.listen((Uint8List data) async {
        if (!_isCallActive || finished) {
          return;
        }

        if (saveRecordings && callAudio.length < _maxSavedBytes) {
          callAudio.addAll(data);
        }
        rolling.addAll(data);
        if (rolling.length > _windowBytes) {
          rolling.removeRange(0, rolling.length - _windowBytes);
        }
        newBytesSinceLast += data.length;

        // Wait for a full 6 s window, then analyse every 2 s; never overlap requests.
        if (rolling.length < _windowBytes ||
            newBytesSinceLast < _hopBytes ||
            inFlight) {
          return;
        }
        newBytesSinceLast = 0;

        final window = List<int>.from(rolling);
        final double level = _rms(window);
        checkedWindows++;
        sumRms += level;
        if (level > maxRms) {
          maxRms = level;
        }
        debugPrint(
            '[VS] window #$checkedWindows rms=${level.toStringAsFixed(5)}');
        if (level < _silentRms) {
          silentWindows++;
          if (silentWindows == 3) {
            latestReason = 'Microphone captured silence during the call '
                '(Android may block call audio capture on this device).';
            debugPrint(latestReason);
          }
          return;
        }

        inFlight = true;
        final result = await CallInterceptorService.analyzeVoiceStreamChunk(
          window,
          phoneNumber: phoneNumber,
          isSavedContact: isSavedContact,
          verificationStatus: verificationStatus,
        );
        inFlight = false;
        analyses++;
        if (speakerVerdictEnabled) {
          latestReason = result['reason'] ?? latestReason;
        } else {
          latestReason = uncertainText;
          if (analyses == 1) {
            await VishingTaskHandler.showVoiceNotification(
                'Voice check: uncertain', uncertainText);
          }
        }
        debugPrint('[VS] analysis #$analyses voiceRisk=${result['voiceRisk']} '
            'flagged=${result['isDeepfake']} sufficient=${result['sufficientAudio']}');
        callerFlags =
            List<String>.from(result['callerFlags'] ?? const <String>[]);

        final action =
            speakerVerdictEnabled ? tracker.update(result) : 'none';
        if (action == 'warn' || action == 'drop') {
          threatDetected = true;
          await VishingTaskHandler.showVoiceNotification(
              'Possible AI voice',
              'Possible AI voice - speakerphone mode, lower accuracy. '
                  'Verify the caller another way.',
              warning: true);
        }
        if (action == 'drop') {
          finished = true;
          _isCallActive = false;
          await _setSpeakerphone(false);
          await _stopAudioStream();
          await CallInterceptorService.dropActiveCall();
          return;
        }
        if (analyses >= _maxAnalyses) {
          finished = true;
          await _setSpeakerphone(false);
          await _stopAudioStream();
        }
      }, onError: (err) => debugPrint('Audio stream error: $err'));

      while (_isCallActive) {
        await Future.delayed(const Duration(milliseconds: 500));
      }
    } catch (e) {
      debugPrint('Failed to start microphone stream: $e');
    } finally {
      await _setSpeakerphone(false);
      await _stopAudioStream();
      if (saveRecordings && callAudio.length > 5 * _bytesPerSecond) {
        savedFile = await _saveCallAudio(callAudio, tracker.peakVoiceRisk);
      }
      await _logCallVerdict(
        phoneNumber: phoneNumber,
        contactName: contactName,
        status: threatDetected
            ? 'High'
            : analyses == 0
                ? 'No speech'
                : speakerVerdictEnabled
                    ? 'Normal'
                    : 'Uncertain',
        direction: direction,
        peakVoiceRisk: tracker.peakVoiceRisk,
        reason: latestReason,
        analyses: analyses,
        silentWindows: silentWindows,
        callerFlags: callerFlags,
        audioSourceName: audioSource.name,
        maxRms: maxRms,
        meanRms: checkedWindows > 0 ? sumRms / checkedWindows : 0.0,
        autoDropped:
            threatDetected && autoDropEnabled && !_isCallActive && finished,
        recordingFile: savedFile,
      );
    }
  }

  /// Collection mode: stream the whole call straight to a raw 16 kHz 16-bit mono .pcm
  /// file (written to disk as it arrives, so long calls do not use much memory).
  static Future<void> _collectSession() async {
    IOSink? sink;
    String path = '';
    int bytes = 0;
    int nextLogAt = 10 * _bytesPerSecond;
    try {
      if (!await Permission.microphone.isGranted) {
        debugPrint('[VS] collection: microphone permission missing');
        return;
      }
      await _setSpeakerphone(true);
      final dir = Directory(_recordingDir);
      if (!await dir.exists()) {
        await dir.create(recursive: true);
      }
      final ts = utcFileStamp(DateTime.now());
      path = '${dir.path}/session_$ts.pcm';
      final IOSink out = File(path).openWrite();
      sink = out;

      _audioRecorder = AudioRecorder();
      final stream = await _audioRecorder!.startStream(RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: _sampleRate,
        numChannels: 1,
        androidConfig: AndroidRecordConfig(audioSource: audioSource),
      ));
      debugPrint('[VS] collection started -> $path');

      _audioStreamSubscription = stream.listen((Uint8List data) {
        out.add(data);
        bytes += data.length;
        if (bytes >= nextLogAt) {
          nextLogAt += 10 * _bytesPerSecond;
          debugPrint('[VS] collecting ${bytes ~/ _bytesPerSecond}s '
              'rms=${_rms(data).toStringAsFixed(4)}');
        }
      }, onError: (err) => debugPrint('Audio stream error: $err'));

      while (_isCallActive) {
        await Future.delayed(const Duration(milliseconds: 500));
      }
    } catch (e) {
      debugPrint('[VS] collection failed: $e');
    } finally {
      await _setSpeakerphone(false);
      await _stopAudioStream();
      try {
        await sink?.flush();
        await sink?.close();
      } catch (_) {}
      debugPrint('[VS] collection saved: $path '
          '(${bytes ~/ _bytesPerSecond} s)');
    }
  }

  /// Writes the captured call audio as a 16 kHz mono WAV and returns the file name.
  static Future<String> _saveCallAudio(List<int> pcm, double peakRisk) async {
    try {
      final dir = Directory(_recordingDir);
      if (!await dir.exists()) {
        await dir.create(recursive: true);
      }
      final ts = utcFileStamp(DateTime.now());
      final name = 'call_${ts}_risk${(peakRisk * 100).round()}.wav';
      final bytes = _wavBytes(Uint8List.fromList(pcm), _sampleRate);
      await File('${dir.path}/$name').writeAsBytes(bytes, flush: true);
      debugPrint('[VS] saved call audio: ${dir.path}/$name');
      return name;
    } catch (e) {
      debugPrint('[VS] could not save call audio: $e');
      return '';
    }
  }

  /// 44-byte RIFF/WAV header + 16-bit mono PCM data.
  static Uint8List _wavBytes(Uint8List pcm, int sampleRate) {
    final header = ByteData(44);
    void ascii(int offset, String text) {
      for (var i = 0; i < text.length; i++) {
        header.setUint8(offset + i, text.codeUnitAt(i));
      }
    }

    ascii(0, 'RIFF');
    header.setUint32(4, 36 + pcm.length, Endian.little);
    ascii(8, 'WAVE');
    ascii(12, 'fmt ');
    header.setUint32(16, 16, Endian.little);
    header.setUint16(20, 1, Endian.little);
    header.setUint16(22, 1, Endian.little);
    header.setUint32(24, sampleRate, Endian.little);
    header.setUint32(28, sampleRate * 2, Endian.little);
    header.setUint16(32, 2, Endian.little);
    header.setUint16(34, 16, Endian.little);
    ascii(36, 'data');
    header.setUint32(40, pcm.length, Endian.little);
    final out = Uint8List(44 + pcm.length);
    out.setRange(0, 44, header.buffer.asUint8List());
    out.setRange(44, 44 + pcm.length, pcm);
    return out;
  }

  static Future<void> _stopAudioStream() async {
    try {
      await _audioStreamSubscription?.cancel();
      _audioStreamSubscription = null;
      if (_audioRecorder != null) {
        if (await _audioRecorder!.isRecording()) {
          await _audioRecorder!.stop();
        }
        await _audioRecorder!.dispose();
        _audioRecorder = null;
      }
    } catch (e) {
      debugPrint('Error stopping audio recorder: $e');
    }
  }

  /// Pre-call risk of the current SIM call, from VishingCallScreeningService (null if none).
  static Map<String, dynamic>? _preCallRisk;

  static Future<void> _logNotAnalysed(String phoneNumber, String contactName) =>
      _logCallVerdict(
        phoneNumber: phoneNumber,
        contactName: contactName,
        status: 'Not analysed',
        direction: 'outgoing',
        peakVoiceRisk: 0,
        reason: 'Outgoing call: not analysed.',
        analyses: 0,
        silentWindows: 0,
        callerFlags: const [],
        audioSourceName: '',
        maxRms: 0,
        meanRms: 0,
        autoDropped: false,
      );

  static Future<void> _logCallVerdict({
    required String phoneNumber,
    required String contactName,
    required String status,
    required String direction,
    required double peakVoiceRisk,
    required String reason,
    required int analyses,
    required int silentWindows,
    required List<String> callerFlags,
    required String audioSourceName,
    required double maxRms,
    required double meanRms,
    required bool autoDropped,
    String recordingFile = '',
  }) async {
    try {
      if (Firebase.apps.isEmpty) {
        await Firebase.initializeApp();
      }
      final user = FirebaseAuth.instance.currentUser;
      if (user == null) {
        debugPrint('Not signed in: call verdict not logged.');
        return;
      }
      await FirebaseFirestore.instance.collection('call_logs').add({
        'ownerUid': user.uid,
        'userEmail': user.email,
        'phone_number': phoneNumber,
        'contact_name': contactName,
        'status': status,
        'isSpoofed': status == 'High',
        'contact_type':
            contactName == 'Unknown Caller' ? 'Unknown' : 'Saved Contact',
        'confidenceScore':
            peakVoiceRisk, // peak calibrated AI-voice risk (0.5 = boundary)
        'terminationReason': reason,
        'analysesCount': analyses,
        'micSilentWindows': silentWindows,
        'callerIdFlags': callerFlags,
        'audioSource': audioSourceName,
        'micMaxRms': maxRms,
        'micMeanRms': meanRms,
        'recordingFile': recordingFile,
        'autoDropped': autoDropped,
        'direction': direction,
        'modelVersion': 'wav2vec2-base-asv-ft-v3',
        if (direction == 'incoming' && _preCallRisk != null)
          'preCallRisk': _preCallRisk,
        'timestamp': FieldValue.serverTimestamp(),
      });
    } catch (e) {
      debugPrint('Failed to log call verdict: $e');
    }
  }

  static Future<void> dispose() async {
    _isCallActive = false;
    await _setSpeakerphone(false);
    await _stopAudioStream();
    await _phoneStateSubscription?.cancel();
  }
}
