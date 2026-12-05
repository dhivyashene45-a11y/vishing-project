import 'dart:async';
import 'package:flutter/foundation.dart';
import '../../config/app_config.dart';
import '../websocket_service.dart';
import 'pcm_chunker.dart';
import 'voip_api.dart';

enum DetectionState { off, analysing, silent, live, lost }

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
  double? rawLogOdds;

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

  void _onMessage(Map<String, dynamic> m) {
    if (_stopped) return;
    _waitingSince = null;
    switch (m['type']) {
      case 'buffering':
        _set(DetectionState.analysing);
      case 'silence':
        debugPrint('[VS] voip quiet: not scored (rms=${m['rms']})');
        _set(updates == 0 ? DetectionState.analysing : DetectionState.silent);
      case 'update':
      case 'alert':
        risk = (m['smoothed_risk_score'] as num?)?.toDouble() ?? 0;
        verdictEnabled = m['verdict'] != 'UNCERTAIN';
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
              'verdict=${m['verdict']} quiet=${m['quiet_windows']} '
              'buffer_rms=${m['rms']} profile=${m['calibration_profile']}');
          debugPrint('[VS] voip windows ${m['windows']}');
        }
        _set(DetectionState.live);
      case 'error':
        debugPrint('[VS] voip server error: ${m['message']}');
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
    _socket?.dispose();
  }
}
