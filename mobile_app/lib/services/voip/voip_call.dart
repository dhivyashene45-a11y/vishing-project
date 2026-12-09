import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:agora_rtc_engine/agora_rtc_engine.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import '../phone_service.dart';
import '../scam_list.dart';
import '../../utils/wav_pcm.dart';
import 'clip_pusher.dart';
import 'remote_audio_recorder.dart';
import 'voip_api.dart';
import 'voip_batch.dart';
import 'voip_detector.dart';
import 'voip_samples.dart';
import 'voip_settings.dart';

enum CallPhase { ringing, connecting, inCall, ended }

/// One in-app call, for the caller or the person called.
class VoipCall extends ChangeNotifier {
  static const _native = MethodChannel('com.example.vishing_shield/role');
  static const _ringSeconds = 45;

  /// Only one call at a time.
  static VoipCall? active;

  final String callId;

  /// The other person's number (E.164), name from my contacts, and whether the number is verified.
  final String peerNumber;
  final bool peerVerified;
  String contactName = '';
  /// Module 1 result for incoming calls, worked out once while ringing. It never changes after
  /// that (Accept does not re-check), and the same map is saved in the call log by finish().
  Map<String, dynamic>? get precheck => _precheck;
  Map<String, dynamic>? _precheck;
  final bool isCaller;

  /// Plays this file into the call instead of the microphone (test mode).
  final String? sampleName;

  /// Simulated caller, batch mode: phone A plays many clips; phone B (auto-answered) saves them.
  BatchSender? batch;
  BatchReceiver? _batchReceiver;
  BatchReceiver? get batchReceiver => _batchReceiver;
  bool autoAnswered = false;

  /// Incoming call that the caller marked as simulated (test audio, no person).
  bool peerSimulated = false;
  ClipPusher? _pusher;
  int? _streamId;

  /// My own microphone (live calls): Agora level 0-255 while I speak, and the "too quiet" hint.
  /// The 40 limit is a first guess; the logged levels are used to check it.
  static const quietLevel = 40;
  static const raisedGain =
      200; // recording volume: 100 = unchanged, 200 = about +6 dB
  double micLevel = 0;
  bool micQuiet = false;
  int recordingGain = 100;
  final List<int> _voicedLevels = [];
  int _volumeReports = 0;

  /// Latest Agora stats of the other person's audio (frame loss %, frozen rate, MOS...).
  Map<String, num> network = {};

  /// Test audio instead of the microphone, sent through the same audio processing.
  bool get simulated => sampleName != null || batch != null;

  /// Batch calls close their screen by themselves.
  bool get autoClose =>
      batch != null || autoAnswered || (_batchReceiver?.active ?? false);

  CallPhase phase = CallPhase.ringing;
  String endReason = '';
  bool muted = false;
  bool speaker = false;
  bool peerJoined = false;
  int seconds = 0;
  VoipDetector? detector;
  final RemoteAudioRecorder _recorder = RemoteAudioRecorder();
  int _frames = 0;

  RtcEngine? _engine;
  AudioFrameObserver? _observer;
  StreamSubscription<DocumentSnapshot<Map<String, dynamic>>>? _docSub;
  Timer? _timer;
  Timer? _ringTimer;
  Timer? _peerTimer;
  bool _answered = false;
  bool _closing = false;
  bool _disposed = false;

  VoipCall._(this.callId, this.peerNumber,
      {required this.isCaller, required this.peerVerified, this.sampleName}) {
    active = this;
    _watch();
  }

  static CollectionReference<Map<String, dynamic>> get _calls =>
      FirebaseFirestore.instance.collection('voip_calls');

  // ------------------------------------------------------------- start
  static Future<VoipCall> start(Map<String, dynamic> callee,
      {String? sampleName,
      String? batchGroup,
      int batchCount = 20,
      Future<void> Function(String callId)? beforeRinging}) async {
    final user = FirebaseAuth.instance.currentUser!;
    final mine = await PhoneService.mine();
    if (mine['number'] == null) {
      throw Exception('Add your phone number in Settings first.');
    }
    if (mine['verified'] == true) {
      await user.getIdToken(true); // the token must contain the verified number
    }
    final doc = _calls.doc();
    await beforeRinging?.call(doc.id); // saves the evaluation label first
    await doc.set({
      'callerUid': user.uid,
      'callerNumber': mine['number'],
      'callerNumberVerified': mine['verified'] == true,
      'calleeUid': callee['uid'],
      'calleeNumber': callee['number'],
      'channelId': doc.id,
      'status': 'ringing',
      'simulated': sampleName != null || batchGroup != null,
      'createdAt': FieldValue.serverTimestamp(),
    });
    final call = VoipCall._(doc.id, callee['number'] as String,
        isCaller: true,
        peerVerified: callee['verified'] == true,
        sampleName: sampleName);
    if (batchGroup != null) {
      call.batch = BatchSender(
          group: batchGroup,
          count: batchCount,
          sendMarker: call._sendMarker,
          onChange: call._notify);
    }
    call._lookUpContact();
    return call;
  }

  factory VoipCall.incoming(String callId, Map<String, dynamic> data) {
    final call = VoipCall._(
        callId, (data['callerNumber'] ?? 'Unknown number').toString(),
        isCaller: false, peerVerified: false);
    call.peerSimulated = data['simulated'] == true;
    if (call.peerSimulated) {
      // Ready for batch clips however the call is answered; idle unless markers arrive.
      call._batchReceiver = BatchReceiver(
          onChange: call._notify, onFirstMarker: call._batchStarted);
    }
    debugPrint('[VS] incoming call $callId simulated=${call.peerSimulated} '
        'batchReceiver=${call._batchReceiver != null} autoAnswer=${BatchReceiver.armed}');
    _native.invokeMethod('setRinging', {'on': true}).ignore();
    call._runPrecheck();
    return call;
  }

  /// Name from my contacts. Only if contacts permission was already given.
  Future<bool> _lookUpContact() async {
    try {
      if (!await Permission.contacts.isGranted) return false;
      final name = await _native.invokeMethod<String>(
          'lookupContactName', {'phoneNumber': peerNumber});
      contactName = name ?? '';
      _notify();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Module 1 for in-app calls: risk of the caller's number, before answering.
  Future<void> _runPrecheck() async {
    if (_precheck != null) return;
    final checkedContacts = await _lookUpContact();
    try {
      final r = await VoipApi.precheck(callId);
      final reasons = List<String>.from(r['reasons'] as List);
      var level = r['level'] as String;
      if (!checkedContacts) {
        reasons.add('Your contacts were not checked (no permission).');
      } else if (contactName.isEmpty) {
        reasons.add('Not in your contacts.');
        if (level == 'low') level = 'medium';
      }
      _precheck ??= {...r, 'level': level, 'reasons': reasons};
      _verifiedFromServer = r['verified'] == true;
    } catch (e) {
      _precheck ??= {
        'level': 'unknown',
        'reasons': ['The number could not be checked: $e'],
      };
    }
    debugPrint('[VS] in-app pre-call risk $callId: ${_precheck!['level']} '
        'flagged=${_precheck!['flagged']} reasons=${_precheck!['reasons']}');
    _notify();
    if (_precheck!['flagged'] == true) await _refuseFlagged();
  }

  /// The server says the caller is on the investigator blocklist, but this phone's copy did not
  /// have the number (not synced yet): refuse the call anyway, unless this user allowed it.
  Future<void> _refuseFlagged() async {
    if (phase != CallPhase.ringing || await ScamList.isAllowed(peerNumber)) return;
    ScamList.syncIfDue(force: true, why: 'server flagged a caller');
    const hit = FlaggedNumber('', null);
    debugPrint('[VS] in-app call $callId refused: flagged by the server, '
        'not yet in this phone\'s list');
    await ScamList.logBlockedCall(peerNumber, hit);
    try {
      await _calls.doc(callId).update(
          {'status': 'declined', 'endedAt': FieldValue.serverTimestamp()});
    } catch (_) {}
    await _close(hit.blockedReason);
  }

  bool? _verifiedFromServer;

  /// For incoming calls the server confirms the number; the caller's own claim is not trusted.
  bool get numberVerified =>
      isCaller ? peerVerified : _verifiedFromServer == true;

  /// Calls that are ringing for me now.
  static Stream<QuerySnapshot<Map<String, dynamic>>> incomingCalls() {
    final uid = FirebaseAuth.instance.currentUser?.uid;
    if (uid == null) return const Stream.empty();
    return _calls
        .where('calleeUid', isEqualTo: uid)
        .where('status', isEqualTo: 'ringing')
        .snapshots();
  }

  void _watch() {
    _ringTimer = Timer(const Duration(seconds: _ringSeconds), () {
      if (phase == CallPhase.ringing) {
        hangUp(isCaller ? 'No answer' : 'Missed call');
      }
    });
    _docSub = _calls.doc(callId).snapshots().listen((snapshot) {
      switch (snapshot.data()?['status']) {
        case 'accepted':
          if (isCaller && phase == CallPhase.ringing) _connect();
        case 'declined':
          _close('Call declined');
        case 'ended':
          _close('Call ended');
      }
    }, onError: (e) {
      debugPrint('[VS] voip call watch error: $e');
      _close('Connection to the call was lost');
    });
  }

  /// Batch receiver: answers simulated calls by itself and saves each clip.
  Future<void> autoAccept() async {
    autoAnswered = true;
    debugPrint('[VS] batch receiver: call $callId answered automatically');
    await accept();
  }

  /// Clips are arriving: this is a batch call, so the voice check is not needed (no call log).
  void _batchStarted() {
    final d = detector;
    detector = null;
    if (d != null) {
      debugPrint(
          '[VS] batch call: voice check stopped, clips are saved instead');
      d.stop();
    }
    _notify();
  }

  Future<void> accept() async {
    if (phase != CallPhase.ringing) return;
    _native.invokeMethod('setRinging', {'on': false}).ignore();
    debugPrint('[VS] accepted $callId; pre-call risk kept: ${_precheck?['level']}');
    phase = CallPhase.connecting;
    _notify();
    try {
      await _calls.doc(callId).update({
        'status': 'accepted',
        'acceptedAt': FieldValue.serverTimestamp(),
      });
      await _connect();
    } catch (e) {
      debugPrint('[VS] voip accept failed: $e');
      await hangUp('Could not answer the call');
    }
  }

  /// An incoming call refused without ringing (caller on the investigator blocklist).
  static Future<void> refuse(String callId) async {
    try {
      await _calls.doc(callId).update({
        'status': 'declined',
        'endedAt': FieldValue.serverTimestamp(),
      });
    } catch (e) {
      debugPrint('[VS] refuse call $callId: $e');
    }
  }

  Future<void> decline() async {
    try {
      await _calls.doc(callId).update({
        'status': 'declined',
        'endedAt': FieldValue.serverTimestamp(),
      });
    } catch (_) {}
    await _close('Call declined');
  }

  // ------------------------------------------------------------- audio
  Future<void> _connect() async {
    if (_closing) return;
    _answered = true;
    _ringTimer?.cancel();
    phase = CallPhase.connecting;
    _notify();
    try {
      if (!await Permission.microphone.request().isGranted) {
        throw Exception('Microphone permission is needed.');
      }
      final t = await VoipApi.token(callId);
      if (_closing) return;
      final sendsTestAudio = isCaller && simulated;

      final engine = createAgoraRtcEngine();
      _engine = engine;
      await engine.initialize(RtcEngineContext(
        appId: t['appId'] as String,
        channelProfile: ChannelProfileType.channelProfileCommunication,
      ));
      engine.registerEventHandler(RtcEngineEventHandler(
        onUserJoined: (_, uid, __) => _onPeerJoined(),
        onUserOffline: (_, uid, __) => hangUp('The other person left'),
        onError: (code, msg) => debugPrint('[VS] agora error $code $msg'),
        onStreamMessage: (_, uid, streamId, data, length, sentTs) =>
            _batchReceiver?.onMarker(data),
        onRemoteAudioStats: (_, stats) => _onNetwork(stats),
        onAudioVolumeIndication: (_, speakers, __, ___) => _onVolume(speakers),
        onConnectionStateChanged: (_, state, reason) {
          debugPrint('[VS] agora $state ($reason)');
          if (state == ConnectionStateType.connectionStateFailed) {
            hangUp('Call connection failed');
          }
        },
      ));
      await engine.enableAudio();
      // The same settings for live and simulated calls, set explicitly so they are known:
      // default profile (Android: 32 kHz voice, up to 18 kbps), default scenario.
      await engine.setAudioProfile(
          profile: AudioProfileType.audioProfileDefault,
          scenario: AudioScenarioType.audioScenarioDefault);
      await engine.setDefaultAudioRouteToSpeakerphone(false); // earpiece
      // AI noise suppression is off by default in Agora; set it explicitly so it is known.
      // Agora's standard echo/noise/gain processing (3A) stays on and cannot be read from here.
      try {
        await engine.setAINSMode(
            enabled: false, mode: AudioAinsMode.ainsModeBalanced);
        debugPrint('[VS] agora audio: profile default, scenario default, '
            'AI noise suppression off, standard 3A on, '
            'sender=${sendsTestAudio ? 'test audio track (3A on)' : 'microphone'}');
      } catch (e) {
        debugPrint('[VS] agora AI noise suppression setting failed: $e');
      }

      // The other person's decoded voice only: 16 kHz, mono, 0.1 s per frame.
      await engine.setPlaybackAudioFrameBeforeMixingParameters(
          sampleRate: 16000, channel: 1, samplesPerCall: 1600);
      final observer = AudioFrameObserver(
        onPlaybackAudioFrameBeforeMixing: (_, uid, frame) {
          final pcm = frame.buffer;
          if (_frames++ % 100 == 0) {
            debugPrint('[VS] agora frame #$_frames uid=$uid '
                'sr=${frame.samplesPerSec} ch=${frame.channels} '
                'samplesPerChannel=${frame.samplesPerChannel} '
                'bytesPerSample=${frame.bytesPerSample} bytes=${pcm?.length} '
                '(requested 16000 Hz, 1 ch, 1600 samples; no resampling in the app)');
          }
          if (pcm != null) {
            _recorder.add(pcm);
            _batchReceiver?.addFrame(pcm);
            detector?.addRemoteFrame(pcm, frame.samplesPerSec, frame.channels);
          }
        },
      );
      _observer = observer;
      engine.getMediaEngine().registerAudioFrameObserver(observer);

      // Test audio replaces the microphone. Agora's echo cancellation, noise suppression and
      // gain control run on it, as they do on a microphone.
      int? trackId;
      if (sendsTestAudio) {
        trackId = await engine.getMediaEngine().createCustomAudioTrack(
            trackType: AudioTrackType.audioTrackDirect,
            config: const AudioTrackConfig(
                enableLocalPlayback: false, enableAudioProcessing: true));
      }
      await engine.joinChannel(
        token: t['token'] as String,
        channelId: t['channelId'] as String,
        uid: t['rtcUid'] as int,
        options: ChannelMediaOptions(
          clientRoleType: ClientRoleType.clientRoleBroadcaster,
          publishMicrophoneTrack: !sendsTestAudio,
          publishCustomAudioTrack: sendsTestAudio,
          publishCustomAudioTrackId: trackId,
          autoSubscribeAudio: true,
        ),
      );
      if (!sendsTestAudio) {
        // my own voice level, with voice activity, 5 times per second
        await engine.enableAudioVolumeIndication(
            interval: 200, smooth: 3, reportVad: true);
      }
      if (sendsTestAudio) {
        _streamId = await engine.createDataStream(
            const DataStreamConfig(syncWithAudio: true, ordered: true));
        _pusher = ClipPusher(engine, trackId!)..start();
      }
      if (_closing) return;
      // Batch calls lie on a table for hours: no proximity screen-off, the screen stays on.
      _native.invokeMethod(
          'setCallMode', {'on': true, 'proximity': !autoClose}).ignore();
      await _recorder.start(callId);
      _peerTimer = Timer(const Duration(seconds: 25), () {
        if (!peerJoined) hangUp('The other phone did not connect');
      });
    } catch (e) {
      debugPrint('[VS] voip connect failed: $e');
      await hangUp(e.toString().replaceFirst('Exception: ', ''));
    }
  }

  Future<void> _onPeerJoined() async {
    if (peerJoined || _closing) return;
    peerJoined = true;
    phase = CallPhase.inCall;
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      seconds++;
      _notify();
    });
    _notify();
    if (batch == null &&
        !autoAnswered &&
        !(_batchReceiver?.active ?? false) &&
        await VoipSettings.detectionEnabled() == true &&
        !_closing) {
      detector = VoipDetector(callId, onChange: _notify, onAlert: _alert);
      await detector!.start();
    }
    if (sampleName != null && !_closing) {
      // Wait, so the other phone is ready before the test voice starts.
      await Future.delayed(const Duration(seconds: 2));
      if (_closing) return;
      try {
        final wav =
            await File(await VoipSamples.toFile(sampleName!)).readAsBytes();
        _pusher?.add(PcmSegment(wavToPcm16Mono(wav), loop: true));
        debugPrint('[VS] simulated caller plays $sampleName');
      } catch (e) {
        debugPrint('[VS] simulated caller failed: $e');
        await hangUp('The test voice could not be played: $e');
      }
    }
    if (batch != null && !_closing) {
      await Future.delayed(const Duration(seconds: 2));
      _runBatch();
    }
  }

  Future<void> _runBatch() async {
    try {
      await batch!.run(callId, _pusher!);
      if (!_closing) await hangUp('Batch finished');
    } catch (e) {
      debugPrint('[VS] batch stopped: $e');
      batch!.status =
          'Stopped: ${e.toString().replaceFirst('Exception: ', '')}';
      if (!_closing) await hangUp(batch!.status);
    }
  }

  void _sendMarker(Map<String, dynamic> marker) {
    final engine = _engine, id = _streamId;
    if (engine == null || id == null) return;
    final data = Uint8List.fromList(utf8.encode(jsonEncode(marker)));
    engine
        .sendStreamMessage(streamId: id, data: data, length: data.length)
        .catchError((e) => debugPrint('[VS] marker not sent: $e'));
  }

  void _onNetwork(RemoteAudioStats st) {
    network = {
      'loss': st.audioLossRate ?? 0,
      'frozenRate': st.frozenRate ?? 0,
      'mos': st.mosValue ?? 0,
      'jitter': st.jitterBufferDelay ?? 0,
      'delay': st.networkTransportDelay ?? 0,
      'e2e': st.e2eDelay ?? 0,
      'quality': st.quality ?? 0,
      'bitrate': st.receivedBitrate ?? 0,
    };
    debugPrint('[VS] agora net t=${seconds}s loss=${network['loss']}% '
        'frozenRate=${network['frozenRate']}% totalFrozen=${st.totalFrozenTime}ms '
        'mos=${network['mos']} jitterBuf=${network['jitter']}ms '
        'netDelay=${network['delay']}ms e2e=${network['e2e']}ms '
        'quality=${network['quality']} qoe=${st.qoeQuality} '
        'reason=${st.qualityChangedReason} bitrate=${network['bitrate']}kbps');
    detector?.reportNetwork(network);
    _batchReceiver?.onNetwork(network);
  }

  void _onVolume(List<AudioVolumeInfo> speakers) {
    for (final s in speakers) {
      if (s.uid != 0) continue; // 0 = me
      micLevel = (s.volume ?? 0).toDouble();
      if (s.vad == 1 && !muted) _voicedLevels.add(s.volume ?? 0);
      if (_voicedLevels.length > 25) {
        _voicedLevels.removeAt(0); // about the last 5 s of my speech
      }
      if (++_volumeReports % 10 == 0) {
        debugPrint('[VS] my mic level=${s.volume} vad=${s.vad} '
            'voicedMedian=${_median()} gain=$recordingGain');
      }
      _checkQuiet();
      _notify();
    }
  }

  int _median() {
    if (_voicedLevels.isEmpty) return 0;
    final l = [..._voicedLevels]..sort();
    return l[l.length ~/ 2];
  }

  /// "Your voice is very quiet": after 15 voiced reports (about 3 s of speech) with a low median.
  /// The first time, the recording gain is raised once to [raisedGain] (Agora protects against clipping).
  void _checkQuiet() {
    if (_voicedLevels.length < 15) return;
    final m = _median();
    if (!micQuiet && m < quietLevel) {
      micQuiet = true;
      debugPrint('[VS] my voice is quiet (median level $m)');
      if (recordingGain == 100 && _engine != null) {
        recordingGain = raisedGain;
        _engine!.adjustRecordingSignalVolume(raisedGain).then(
            (_) => debugPrint('[VS] recording gain raised to $raisedGain'),
            onError: (e) => debugPrint('[VS] recording gain not changed: $e'));
      }
    } else if (micQuiet && m >= quietLevel + 10) {
      micQuiet = false;
    }
  }

  Future<void> _alert() async {
    _notify();
    for (var i = 0; i < 3; i++) {
      HapticFeedback.vibrate();
      await Future.delayed(const Duration(milliseconds: 500));
    }
  }

  Future<void> toggleMute() async {
    muted = !muted;
    await _engine?.muteLocalAudioStream(muted);
    _notify();
  }

  Future<void> toggleSpeaker() async {
    speaker = !speaker;
    await _engine?.setEnableSpeakerphone(speaker);
    _notify();
  }

  // ------------------------------------------------------------- end
  Future<void> hangUp([String reason = 'Call ended']) async {
    if (_closing) return;
    try {
      // Only a call that is still ringing or accepted can be ended (firestore.rules). Agora often
      // reports "the other person left" before Firestore shows that they ended the call, so read
      // the status first instead of writing blindly (that gave PERMISSION_DENIED in the log).
      final ref = _calls.doc(callId);
      await FirebaseFirestore.instance.runTransaction((tx) async {
        final status = (await tx.get(ref)).data()?['status'];
        if (status == 'ringing' || status == 'accepted') {
          tx.update(ref,
              {'status': 'ended', 'endedAt': FieldValue.serverTimestamp()});
        }
      }).timeout(const Duration(seconds: 4));
    } catch (e) {
      debugPrint('[VS] voip end not saved (no internet?): $e');
    }
    await _close(reason);
  }

  Future<void> _close(String reason) async {
    if (_closing) return;
    _closing = true;
    endReason = reason;
    _timer?.cancel();
    _ringTimer?.cancel();
    _peerTimer?.cancel();
    _docSub?.cancel().ignore();
    _native.invokeMethod('setRinging', {'on': false}).ignore();
    _native.invokeMethod('setCallMode', {'on': false}).ignore();
    _pusher?.stop();
    final engine = _engine;
    _engine = null;
    try {
      await detector?.stop();
      await _recorder.stop();
      if (engine != null) {
        if (_observer != null) {
          engine.getMediaEngine().unregisterAudioFrameObserver(_observer!);
        }
        await engine.leaveChannel();
        await engine.release();
      }
    } catch (e) {
      debugPrint('[VS] agora close: $e');
    }
    // With detection off there is no result, so no log is saved.
    if (_answered && detector != null) {
      try {
        final p = _precheck;
        final r = await VoipApi.finish(callId,
            contactName: contactName,
            preCallRisk: p == null
                ? null
                : {'level': p['level'], 'reasons': p['reasons']});
        debugPrint('[VS] voip log saved: ${r['logId']} status=${r['status']}');
      } catch (e) {
        debugPrint('[VS] voip log not saved: $e');
        endReason = '$reason (result not saved)';
      }
    }
    phase = CallPhase.ended;
    if (active == this) active = null;
    _notify();
  }

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
