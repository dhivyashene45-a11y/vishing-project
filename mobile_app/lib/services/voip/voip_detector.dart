import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import '../../config/app_config.dart';
import '../websocket_service.dart';
import 'pcm_chunker.dart';
import 'voip_api.dart';

enum DetectionState { off, analysing, silent, poor, live, lost }

/// Sends the other person's voice to the backend and reports the risk.
/// The server keeps the last 6 s, so only new audio is sent (every 2 s).
class VoipDetector {
  final String callId;
  final VoidCallback onChange;
  final VoidCallback onAlert;

  DetectionState state = DetectionState.analysing;
  double risk = 0;
  double lastRms = 0;
  int updates = 0;
  bool alerted = false;

  /// false = the server gives scores only (not calibrated): show 'Uncertain'.
  bool verdictEnabled = true;

  /// Whole-call verdict from the server: 'AI likely', 'Human likely' or 'Uncertain'.
  String callVerdict = 'Uncertain';
  double? rawLogOdds;

  /// Seconds of good speech in the call-level score (the alert needs at least 20 s).
  double goodSeconds = 0;
  int poorUpdates = 0;
  String poorReason = '';

  /// The server's reason when the voice check stopped (e.g. the daily database quota).
  String serverMessage = '';

  WebSocketService? _socket;
  StreamSubscription<Map<String, dynamic>>? _messages;
  Timer? _watchdog;
  final PcmChunker _chunker = PcmChunker();
  int _chunks = 0;
  DateTime? _waitingSince; // audio sent, no answer yet
  bool _badFormatLogged = false;
  bool _stopped = false;

  VoipDetector(this.callId, {required this.onChange, required this.onAlert});

  Future<void> start() async {
    try {
      final token = await VoipApi.idToken();
      if (_stopped) return;
      final socket = WebSocketService(callId, channel: 'voip', token: token);
      _socket = socket;
      _messages = socket.messages.listen(_onMessage);
      socket.connect(AppConfig.backendBaseUrl);
    } catch (e) {
      debugPrint('[VS] voip detection could not start: $e');
      _set(DetectionState.lost);
    }
    if (_stopped) return;
    // Never leave an old green result on screen when the server is gone.
    _watchdog = Timer.periodic(const Duration(seconds: 2), (_) {
      final since = _waitingSince;
      if (since != null && DateTime.now().difference(since).inSeconds > 10) {
        _set(DetectionState.lost);
      }
    });
  }

  /// Called about 10 times per second by Agora. Must stay fast.
  void addRemoteFrame(Uint8List pcm, int? sampleRate, int? channels) {
    if (_stopped) return;
    if (sampleRate != 16000 || channels != 1) {
      if (!_badFormatLogged) {
        _badFormatLogged = true;
        debugPrint('[VS] wrong remote audio format: $sampleRate Hz, $channels ch');
        _set(DetectionState.lost);
      }
      return;
    }
    for (final chunk in _chunker.add(pcm)) {
      _chunks++;
      lastRms = PcmChunker.rms(chunk);
      debugPrint('[VS] voip remote #$_chunks rms=${lastRms.toStringAsFixed(4)}');
      _waitingSince ??= DateTime.now();
      _socket?.sendAudio(chunk);
      onChange();
    }
  }

  /// Agora remote audio stats for this call (every 2 s). Heavy loss makes the server skip a window.
  void reportNetwork(Map<String, num> stats) {
    _socket?.sendText(jsonEncode({'type': 'net', ...stats}));
  }

  void _onMessage(Map<String, dynamic> m) {
    if (_stopped) return;
    _waitingSince = null;
    switch (m['type']) {
      case 'buffering':
        _set(DetectionState.analysing);
      case 'silence':
        debugPrint('[VS] voip quiet: not scored (rms=${m['rms']})');
        _set(updates == 0 ? DetectionState.analysing : DetectionState.silent);
      case 'poor':
        poorUpdates++;
        poorReason = '${m['reason']}';
        debugPrint('[VS] voip poor audio: not scored (${m['reason']}, '
            'snr=${m['snr_db']} dB, loss=${m['loss']}%, rms=${m['rms']})');
        _set(DetectionState.poor);
      case 'update':
      case 'alert':
        // whole-call score (median of all good windows); the 6 s score is only logged
        risk = (m['call_risk_score'] as num?)?.toDouble() ??
            (m['smoothed_risk_score'] as num?)?.toDouble() ??
            0;
        goodSeconds = (m['good_speech_seconds'] as num?)?.toDouble() ?? goodSeconds;
        verdictEnabled = m['verdict_enabled'] as bool? ?? m['verdict'] != 'UNCERTAIN';
        callVerdict = m['call_verdict'] as String? ?? callVerdict;
        rawLogOdds = (m['raw_log_odds'] as num?)?.toDouble();
        if (m['type'] == 'alert') {
          if (!alerted) {
            alerted = true;
            debugPrint('[VS] voip ALERT risk=${risk.toStringAsFixed(3)} '
                'at ${m['call_seconds']}s of audio');
            onAlert();
          }
        } else {
          updates++;
          debugPrint('[VS] voip result #$updates risk=${risk.toStringAsFixed(3)} '
              'raw_p=${m['raw_spoof_probability']} raw_lo=${m['raw_log_odds']} '
              'verdict=${m['verdict']} call_verdict=${m['call_verdict']} '
              'model=${m['model_version']} quiet=${m['quiet_windows']} '
              'six_s=${m['smoothed_risk_score']} good=${m['good_speech_seconds']}s '
              'snr=${m['snr_db']} dB '
              'buffer_rms=${m['rms']} profile=${m['calibration_profile']}');
          debugPrint('[VS] voip windows ${m['windows']}');
        }
        _set(DetectionState.live);
      case 'error':
        debugPrint('[VS] voip server error: ${m['message']}');
        serverMessage = '${m['message'] ?? ''}';
        _set(DetectionState.lost);
    }
  }

  void _set(DetectionState s) {
    if (_stopped) return;
    state = s;
    onChange();
  }

  Future<void> stop() async {
    _stopped = true;
    _watchdog?.cancel();
    await _messages?.cancel();
    await _socket?.dispose(); // close code 1000 before the call's audio engine is released
  }
}
