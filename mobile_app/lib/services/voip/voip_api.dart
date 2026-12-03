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

  static Future<Map<String, dynamic>> lookup(String email) =>
      _post('lookup', {'email': email});

  static Future<Map<String, dynamic>> token(String callId) =>
      _post('token', {'callId': callId});

  static Future<Map<String, dynamic>> finish(String callId) =>
      _post('calls/$callId/finish');
}
