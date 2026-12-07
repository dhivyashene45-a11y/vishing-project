import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import '../config/app_config.dart';
import 'api_error.dart';

/// Talks to the FastAPI backend (POST /api/v1/calls/analyze).
///
/// Backend v2 response (relevant fields):
///   is_vishing            bool   decided by the voice model only
///   voice_risk_score      0..1   calibrated, 0.5 = decision boundary  <- show this as "AI-voice risk"
///   voice_confidence      low | medium | high
///   risk_score            0..1   overall = 0.8 x voice + 0.2 x caller-ID
///   caller_id_flags       ["NUMBER_HIDDEN", "UNUSUAL_NUMBER_FORMAT", "CARRIER_VERIFICATION_FAILED"]
///   sufficient_audio      false when < 2 s of speech was analysed
///   warnings              human-readable strings
class CallInterceptorService {
  static const MethodChannel _channel =
      MethodChannel('com.example.vishing_shield/blocked_call');

  /// Keep ONE base URL for the whole app (move to a shared config file if you like).
  /// Physical phone on Wi-Fi: your PC's LAN IP. With `adb reverse tcp:8000 tcp:8000`: 127.0.0.1.
  static const String baseUrl = AppConfig.backendBaseUrl;
  static const String _apiUrl = '$baseUrl/api/v1/calls/analyze';

  /// Instantly terminates the active call via Android TelecomManager native bridge.
  /// Only call this after several consecutive high-confidence detections (see CallRiskTracker).
  static Future<void> dropActiveCall() async {
    try {
      await _channel.invokeMethod('endCall');
    } catch (e) {
      debugPrint('Failed to drop active call: $e');
    }
  }

  /// Wraps raw 16 kHz 16-bit mono PCM bytes in a WAV header and sends it to the backend.
  /// Send at least ~4 s of audio per request (the model scores 4 s windows); 6-10 s is better.
  static Future<Map<String, dynamic>> analyzeVoiceStreamChunk(
    List<int> pcmChunk, {
    String phoneNumber = 'Unknown',
    bool isSavedContact = false,
    int verificationStatus = 0, // Android: 0 not verified, 1 passed, 2 failed
    int sampleRate = 16000,
  }) async {
    if (pcmChunk.isEmpty) {
      return _neutral('Buffering audio...');
    }
    try {
      final wavBytes =
          wrapPcmInWavHeader(Uint8List.fromList(pcmChunk), sampleRate);

      final request = http.MultipartRequest('POST', Uri.parse(_apiUrl))
        ..fields['phone_number'] = phoneNumber
        ..fields['is_saved_contact'] = isSavedContact.toString()
        ..fields['caller_verification_status'] = verificationStatus.toString()
        ..files.add(http.MultipartFile.fromBytes('audio', wavBytes,
            filename: 'live_chunk.wav'));

      final streamed =
          await request.send().timeout(const Duration(seconds: 10));
      final response = await http.Response.fromStream(streamed);

      if (response.statusCode != 200) {
        debugPrint('ML API HTTP ${response.statusCode}: ${response.body}');
        return _neutral(
            apiErrorMessage(
                response, 'Server error (${response.statusCode}) during analysis.'),
            error: true);
      }

      final data = jsonDecode(response.body) as Map<String, dynamic>;
      final bool isVishing = data['is_vishing'] ?? false;
      final double voiceRisk =
          _d(data['voice_risk_score'] ?? data['risk_score']);
      final double overallRisk = _d(data['risk_score']);
      final String voiceConfidence =
          (data['voice_confidence'] ?? 'low').toString();
      final bool sufficientAudio = data['sufficient_audio'] ?? true;
      final List<String> callerFlags =
          List<String>.from(data['caller_id_flags'] ?? const <String>[]);
      final List<String> warnings =
          List<String>.from(data['warnings'] ?? const <String>[]);
      final String label = (data['label'] ?? 'LEGITIMATE_VOICE').toString();

      final pct = (voiceRisk * 100).toStringAsFixed(0);
      final String reason = isVishing
          ? 'Possible AI-generated voice ($pct% AI-voice risk, $voiceConfidence confidence).'
          : callerFlags.isNotEmpty
              ? 'Voice sounds human, but caller ID is suspicious: ${callerFlags.join(", ")}.'
              : 'Voice sounds human ($pct% AI-voice risk).';

      return {
        // legacy keys (unchanged meaning for existing callers)
        'isDeepfake': isVishing,
        'confidence': voiceRisk,
        'reason': reason,
        // new keys
        'voiceRisk': voiceRisk,
        'overallRisk': overallRisk,
        'voiceConfidence': voiceConfidence,
        'sufficientAudio': sufficientAudio,
        'callerFlags': callerFlags,
        'warnings': warnings,
        'label': label,
        'error': false,
      };
    } catch (e) {
      debugPrint('ML API Connection Error: $e');
      return _neutral('Network error - could not reach the analysis server.',
          error: true);
    }
  }

  static Map<String, dynamic> _neutral(String reason, {bool error = false}) => {
        'isDeepfake': false,
        'confidence': 0.0,
        'reason': reason,
        'voiceRisk': 0.0,
        'overallRisk': 0.0,
        'voiceConfidence': 'low',
        'sufficientAudio': false,
        'callerFlags': <String>[],
        'warnings': <String>[],
        'label': 'UNKNOWN',
        'error': error,
      };

  static double _d(dynamic v) =>
      v is num ? v.toDouble() : double.tryParse('$v') ?? 0.0;

  /// Prepends a standard 44-byte RIFF/WAV header so the backend can decode raw PCM.
  static Uint8List wrapPcmInWavHeader(Uint8List pcmData, int sampleRate) {
    const int numChannels = 1;
    const int bitsPerSample = 16;
    final int byteRate = sampleRate * numChannels * (bitsPerSample ~/ 8);
    const int blockAlign = numChannels * (bitsPerSample ~/ 8);
    final int dataSize = pcmData.length;

    final header = ByteData(44);
    void ascii(int offset, String s) {
      for (var i = 0; i < s.length; i++) {
        header.setUint8(offset + i, s.codeUnitAt(i));
      }
    }

    ascii(0, 'RIFF');
    header.setUint32(4, 36 + dataSize, Endian.little);
    ascii(8, 'WAVE');
    ascii(12, 'fmt ');
    header.setUint32(16, 16, Endian.little);
    header.setUint16(20, 1, Endian.little);
    header.setUint16(22, numChannels, Endian.little);
    header.setUint32(24, sampleRate, Endian.little);
    header.setUint32(28, byteRate, Endian.little);
    header.setUint16(32, blockAlign, Endian.little);
    header.setUint16(34, bitsPerSample, Endian.little);
    ascii(36, 'data');
    header.setUint32(40, dataSize, Endian.little);

    final wav = Uint8List(44 + dataSize);
    wav.setRange(0, 44, header.buffer.asUint8List());
    wav.setRange(44, 44 + dataSize, pcmData);
    return wav;
  }
}

/// Decides when to WARN and when (optionally) to DROP a call, using several results in a row.
/// A single 4 s window misclassifies ~10% of real voices, so never act on one result alone.
class CallRiskTracker {
  final int
      warnAfter; // consecutive AI-voice detections before warning the user
  final int
      dropAfter; // consecutive high-confidence detections before auto-dropping (0 = never)
  int _consecutive = 0;
  int _consecutiveHigh = 0;
  double peakVoiceRisk = 0.0;
  bool warned = false;

  CallRiskTracker({this.warnAfter = 2, this.dropAfter = 0});

  /// Returns 'none', 'warn' (show alert once) or 'drop'.
  String update(Map<String, dynamic> result) {
    if (result['error'] == true || result['sufficientAudio'] != true) {
      return 'none';
    }
    final bool flagged = result['isDeepfake'] == true;
    final bool high = flagged && result['voiceConfidence'] == 'high';
    _consecutive = flagged ? _consecutive + 1 : 0;
    _consecutiveHigh = high ? _consecutiveHigh + 1 : 0;
    final double r = (result['voiceRisk'] ?? 0.0) as double;
    if (r > peakVoiceRisk) {
      peakVoiceRisk = r;
    }

    if (dropAfter > 0 && _consecutiveHigh >= dropAfter) {
      return 'drop';
    }
    if (!warned && _consecutive >= warnAfter) {
      warned = true;
      return 'warn';
    }
    return 'none';
  }

  void reset() {
    _consecutive = 0;
    _consecutiveHigh = 0;
    peakVoiceRisk = 0.0;
    warned = false;
  }
}
