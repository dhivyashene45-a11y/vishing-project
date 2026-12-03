import 'dart:convert';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;
import '../config/app_config.dart';

/// Email codes. The backend makes, sends and checks them.
/// The app never sees the code and never touches it in Firestore.
class OtpService {
  /// Sends a code to the signed-in user's email.
  static Future<Map<String, dynamic>> sendEmailOtp(String email) =>
      _post('send', {});

  static Future<Map<String, dynamic>> verifyOtp(
      String email, String enteredOtp) async {
    final result = await _post('verify', {'otp': enteredOtp.trim()});
    if (result['success'] == true) {
      // Get a new token that says the email is verified.
      await FirebaseAuth.instance.currentUser?.getIdToken(true);
    }
    return result;
  }

  static Future<Map<String, dynamic>> _post(
      String action, Map<String, dynamic> body) async {
    try {
      final token = await FirebaseAuth.instance.currentUser?.getIdToken();
      if (token == null) {
        return {'success': false, 'message': 'Please sign in first.'};
      }
      final response = await http
          .post(
            Uri.parse('${AppConfig.backendBaseUrl}/api/v1/otp/$action'),
            headers: {
              'Content-Type': 'application/json',
              'Authorization': 'Bearer $token',
            },
            body: jsonEncode(body),
          )
          .timeout(const Duration(seconds: 25));
      if (response.statusCode == 200) {
        return {'success': true};
      }
      final detail = (jsonDecode(response.body) as Map)['detail'];
      return {
        'success': false,
        'message': detail is String ? detail : 'Something went wrong.',
      };
    } catch (_) {
      return {'success': false, 'message': 'Could not reach the server.'};
    }
  }
}
