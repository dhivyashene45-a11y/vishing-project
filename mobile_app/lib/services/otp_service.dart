import 'dart:convert';
import 'package:flutter/foundation.dart' show debugPrint;
import 'package:http/http.dart' as http;
import 'package:cloud_firestore/cloud_firestore.dart';

class OtpService {
  // Update this with your PC's local IP address (e.g. http://192.168.1.50/vishing_api/send_otp.php)
  static const String _sendOtpUrl =
      "http://10.122.86.216/vishing_api/send_otp.php";

  /// Triggers PHP backend to generate OTP and send email
  static Future<Map<String, dynamic>> sendEmailOtp(String email) async {
    try {
      final response = await http
          .post(
            Uri.parse(_sendOtpUrl),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'email': email.trim()}),
          )
          .timeout(const Duration(seconds: 15));

      if (response.statusCode == 200) {
        final data = jsonDecode(response.body);
        if (data['success'] == true && data['otp'] != null) {
          String generatedOtp = data['otp'].toString();
          int currentTime = DateTime.now().millisecondsSinceEpoch ~/ 1000;
          int expiresAt = currentTime + 300; // 5 mins expiry

          // Save directly using Flutter's Firestore plugin (bypasses PHP auth issues)
          await FirebaseFirestore.instance
              .collection('email_otps')
              .doc(email.trim())
              .set({
            'otp': generatedOtp,
            'createdAt': currentTime,
            'expiresAt': expiresAt,
          });
        }
        return data;
      } else {
        return {
          'success': false,
          'message': 'Server error code: ${response.statusCode}'
        };
      }
    } catch (e) {
      return {'success': false, 'message': 'Network error: $e'};
    }
  }

  static Future<Map<String, dynamic>> verifyBackendCredentials(
      String email, String password) async {
    try {
      final response = await http.post(
        Uri.parse(
            'http://10.122.86.216/vishing_api/login.php'), // Update to your PHP server URL
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'email': email,
          'password': password,
        }),
      );

      if (response.statusCode == 200) {
        return jsonDecode(response.body);
      }
    } catch (e) {
      debugPrint("Backend verify error: $e");
    }
    return {'success': false, 'message': 'Backend authentication failed'};
  }

  /// Verifies OTP directly against Firestore email_otps collection
  static Future<Map<String, dynamic>> verifyOtp(
      String email, String enteredOtp) async {
    try {
      DocumentSnapshot doc = await FirebaseFirestore.instance
          .collection('email_otps')
          .doc(email.trim())
          .get();

      if (!doc.exists) {
        return {
          'success': false,
          'message': 'No OTP requested for this email.'
        };
      }

      Map<String, dynamic> data = doc.data() as Map<String, dynamic>;
      String storedOtp = data['otp']?.toString() ?? '';
      int expiresAt = data['expiresAt'] is int
          ? data['expiresAt']
          : int.tryParse(data['expiresAt'].toString()) ?? 0;
      int currentTime = DateTime.now().millisecondsSinceEpoch ~/ 1000;

      if (currentTime > expiresAt) {
        return {'success': false, 'message': 'OTP has expired. Please resend.'};
      }

      if (storedOtp == enteredOtp.trim()) {
        // Delete document once verified successfully so it cannot be reused
        await FirebaseFirestore.instance
            .collection('email_otps')
            .doc(email.trim())
            .delete();
        return {'success': true, 'message': 'OTP verified successfully!'};
      } else {
        return {
          'success': false,
          'message': 'Invalid OTP code. Please try again.'
        };
      }
    } catch (e) {
      return {'success': false, 'message': 'Verification failed: $e'};
    }
  }
}
