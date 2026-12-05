import 'dart:async';
import 'package:agora_rtc_engine/agora_rtc_engine.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:permission_handler/permission_handler.dart';
import '../phone_service.dart';
import 'remote_audio_recorder.dart';
import 'voip_api.dart';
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
  Map<String, dynamic>? precheck; // incoming calls only
  final bool isCaller;

  /// Plays this file into the call instead of the microphone (test mode).
  final String? sampleName;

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
      'simulated': sampleName != null,
      'createdAt': FieldValue.serverTimestamp(),
    });
    final call = VoipCall._(doc.id, callee['number'] as String,
        isCaller: true,
        peerVerified: callee['verified'] == true,
        sampleName: sampleName);
    call._lookUpContact();
    return call;
  }

  factory VoipCall.incoming(String callId, Map<String, dynamic> data) {
    final call = VoipCall._(
        callId, (data['callerNumber'] ?? 'Unknown number').toString(),
        isCaller: false, peerVerified: false);
    _native.invokeMethod('setRinging', {'on': true}).ignore();
    call._runPrecheck();
    return call;
  }

  /// Name from my contacts. Only if contacts permission was already given.
  Future<bool> _lookUpContact() async {
    try {
      if (!await Permission.contacts.isGranted) return false;
      final name = await _native
          .invokeMethod<String>('lookupContactName', {'phoneNumber': peerNumber});
      contactName = name ?? '';
      _notify();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Module 1 for in-app calls: risk of the caller's number, before answering.
  Future<void> _runPrecheck() async {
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
      precheck = {...r, 'level': level, 'reasons': reasons};
      _verifiedFromServer = r['verified'] == true;
    } catch (e) {
      precheck = {
        'level': 'unknown',
        'reasons': ['The number could not be checked: $e'],
      };
    }
    _notify();
  }

  bool? _verifiedFromServer;

  /// For incoming calls the server confirms the number; the caller's own claim is not trusted.
  bool get numberVerified => isCaller ? peerVerified : _verifiedFromServer == true;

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

  Future<void> accept() async {
    if (phase != CallPhase.ringing) return;
    _native.invokeMethod('setRinging', {'on': false}).ignore();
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
      final sample =
          sampleName == null ? null : await VoipSamples.toFile(sampleName!);
      if (_closing) return;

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
        onConnectionStateChanged: (_, state, reason) {
          debugPrint('[VS] agora $state ($reason)');
          if (state == ConnectionStateType.connectionStateFailed) {
            hangUp('Call connection failed');
          }
        },
      ));
      await engine.enableAudio();
      await engine.setDefaultAudioRouteToSpeakerphone(false); // earpiece
      // AI noise suppression is off by default in Agora; set it explicitly so it is known.
      // Agora's standard echo/noise/gain processing (3A) stays on and cannot be read from here.
      try {
        await engine.setAINSMode(
            enabled: false, mode: AudioAinsMode.ainsModeBalanced);
        debugPrint('[VS] agora AI noise suppression: off');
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
            detector?.addRemoteFrame(
                pcm, frame.samplesPerSec, frame.channels);
          }
        },
      );
      _observer = observer;
      engine.getMediaEngine().registerAudioFrameObserver(observer);

      await engine.joinChannel(
        token: t['token'] as String,
        channelId: t['channelId'] as String,
        uid: t['rtcUid'] as int,
        options: const ChannelMediaOptions(
          clientRoleType: ClientRoleType.clientRoleBroadcaster,
          publishMicrophoneTrack: true,
          autoSubscribeAudio: true,
        ),
      );
      if (sample != null) {
        // Test mode: silence the microphone and publish the file instead.
        await engine.adjustRecordingSignalVolume(0);
        await engine.adjustAudioMixingPlayoutVolume(0);
      }
      if (_closing) return;
      _native.invokeMethod('setCallMode', {'on': true}).ignore();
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
    if (await VoipSettings.detectionEnabled() == true && !_closing) {
      detector = VoipDetector(callId, onChange: _notify, onAlert: _alert);
      await detector!.start();
    }
    if (sampleName != null && !_closing) {
      // Wait, so the other phone is ready before the test voice starts.
      await Future.delayed(const Duration(seconds: 2));
      if (_closing) return;
      try {
        await _engine?.startAudioMixing(
            filePath: await VoipSamples.toFile(sampleName!),
            loopback: false,
            cycle: -1);
        debugPrint('[VS] simulated caller plays $sampleName');
      } catch (e) {
        debugPrint('[VS] simulated caller failed: $e');
        await hangUp('The test voice could not be played');
      }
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
      await _calls.doc(callId).update({
        'status': 'ended',
        'endedAt': FieldValue.serverTimestamp(),
      }).timeout(const Duration(seconds: 4));
    } catch (_) {
      // Already ended by the other person, or no internet.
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
        final r = await VoipApi.finish(callId, contactName: contactName);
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
