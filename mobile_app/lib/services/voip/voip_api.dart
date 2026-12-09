import 'dart:convert';
import 'dart:typed_data';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;
import '../../config/app_config.dart';
import '../api_error.dart';

class VoipApi {
  static Future<String> idToken() async {
    final token = await FirebaseAuth.instance.currentUser?.getIdToken();
    if (token == null) {
      throw Exception('Please sign in first.');
    }
    return token;
  }

  static Future<Map<String, dynamic>> _post(String path,
      [Map<String, dynamic> body = const {}]) async {
    final response = await http
        .post(
          Uri.parse('${AppConfig.backendBaseUrl}/api/v1/voip/$path'),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ${await idToken()}',
          },
          body: jsonEncode(body),
        )
        .timeout(const Duration(seconds: 15));
    return checkedJson(response);
  }

  static Future<void> evalLabel(Map<String, dynamic> label) =>
      _post('eval/label', label);

  static Future<Map<String, dynamic>> evalProgress() async {
    final response = await http.get(
      Uri.parse('${AppConfig.backendBaseUrl}/api/v1/voip/eval/progress'),
      headers: {'Authorization': 'Bearer ${await idToken()}'},
    ).timeout(const Duration(seconds: 15));
    return checkedJson(response, 'Server error');
  }

  /// By exact number. Returns uid, displayName, number, verified.
  static Future<Map<String, dynamic>> lookup(String number) =>
      _post('lookup', {'number': number});

  static Future<Map<String, dynamic>> precheck(String callId) async {
    final response = await http.get(
      Uri.parse(
          '${AppConfig.backendBaseUrl}/api/v1/voip/calls/$callId/precheck'),
      headers: {'Authorization': 'Bearer ${await idToken()}'},
    ).timeout(const Duration(seconds: 10));
    return checkedJson(response);
  }

  static Future<void> report(String number, String reason) async {
    final response = await http
        .post(
          Uri.parse('${AppConfig.backendBaseUrl}/api/v1/numbers/report'),
          headers: {
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ${await idToken()}',
          },
          body: jsonEncode({'number': number, 'reason': reason}),
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) throw Exception(apiErrorMessage(response));
  }

  static Future<Map<String, dynamic>> token(String callId) =>
      _post('token', {'callId': callId});

  /// [preCallRisk]: the card shown while ringing, so the call log keeps exactly that.
  static Future<Map<String, dynamic>> finish(String callId,
          {String contactName = '', Map<String, dynamic>? preCallRisk}) =>
      _post('calls/$callId/finish', {
        'contactName': contactName,
        if (preCallRisk != null) 'preCallRisk': preCallRisk,
      });
  // ------------------------------------------------------------- simulated caller, batch mode
  static Future<Map<String, dynamic>> batchStart(
          String callId, String group, int count) =>
      _post('batch/start', {'callId': callId, 'group': group, 'count': count});

  static Uri _batchUri(String path) =>
      Uri.parse('${AppConfig.backendBaseUrl}/api/v1/voip/batch/$path');

  /// The clip as a WAV file (16 kHz mono).
  static Future<Uint8List> batchClip(String batchId, int index) async {
    final response = await http.get(_batchUri('$batchId/clips/$index'),
        headers: {'Authorization': 'Bearer ${await idToken()}'}).timeout(
        const Duration(seconds: 30));
    if (response.statusCode != 200) {
      throw Exception(apiErrorMessage(response,
          'Clip ${index + 1} could not be downloaded (${response.statusCode}).'));
    }
    return response.bodyBytes;
  }

  /// What this phone received for one clip: 16-bit PCM, 16 kHz, mono.
  static Future<Map<String, dynamic>> batchUpload(
      String batchId, int index, Uint8List pcm,
      [Map<String, String> network = const {}]) async {
    final response = await http
        .post(
            _batchUri('$batchId/clips/$index')
                .replace(queryParameters: network.isEmpty ? null : network),
            headers: {
              'Content-Type': 'application/octet-stream',
              'Authorization': 'Bearer ${await idToken()}',
            },
            body: pcm)
        .timeout(const Duration(seconds: 60));
    return checkedJson(response);
  }

  /// How many clips of this batch phone B has uploaded.
  static Future<Map<String, dynamic>> batchStatus(String batchId) async {
    final response = await http.get(_batchUri('$batchId/status'),
        headers: {'Authorization': 'Bearer ${await idToken()}'}).timeout(
        const Duration(seconds: 15));
    return checkedJson(response, 'Server error');
  }

  static Future<Map<String, dynamic>> batchProgress() async {
    final response = await http.get(_batchUri('progress'),
        headers: {'Authorization': 'Bearer ${await idToken()}'}).timeout(
        const Duration(seconds: 15));
    return checkedJson(response, 'Server error');
  }
}
