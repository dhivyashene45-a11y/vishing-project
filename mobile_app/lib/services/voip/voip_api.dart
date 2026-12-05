import 'dart:convert';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;
import '../../config/app_config.dart';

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
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    if (response.statusCode != 200) {
      throw Exception(data['detail'] is String
          ? data['detail']
          : 'Server error ${response.statusCode}');
    }
    return data;
  }

  static Future<void> evalLabel(Map<String, dynamic> label) =>
      _post('eval/label', label);

  static Future<Map<String, dynamic>> evalProgress() async {
    final response = await http.get(
      Uri.parse('${AppConfig.backendBaseUrl}/api/v1/voip/eval/progress'),
      headers: {'Authorization': 'Bearer ${await idToken()}'},
    ).timeout(const Duration(seconds: 15));
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    if (response.statusCode != 200) {
      throw Exception(data['detail'] ?? 'Server error');
    }
    return data;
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
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    if (response.statusCode != 200) throw Exception(data['detail']);
    return data;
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
    if (response.statusCode != 200) {
      throw Exception((jsonDecode(response.body) as Map)['detail']);
    }
  }

  static Future<Map<String, dynamic>> token(String callId) =>
      _post('token', {'callId': callId});

  static Future<Map<String, dynamic>> finish(String callId,
          {String contactName = ''}) =>
      _post('calls/$callId/finish', {'contactName': contactName});
}
