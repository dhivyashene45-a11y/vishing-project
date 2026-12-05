import 'dart:async';
import 'dart:convert';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;
import '../config/app_config.dart';

/// The user's own phone number for in-app calls.
class PhoneService {
  static Future<Map<String, dynamic>> _call(String method, String path,
      [Map<String, dynamic>? body]) async {
    final token = await FirebaseAuth.instance.currentUser?.getIdToken();
    if (token == null) throw Exception('Please sign in first.');
    final uri = Uri.parse('${AppConfig.backendBaseUrl}/api/v1/$path');
    final headers = {
      'Authorization': 'Bearer $token',
      'Content-Type': 'application/json',
    };
    final response = await switch (method) {
      'GET' => http.get(uri, headers: headers),
      'DELETE' => http.delete(uri, headers: headers),
      _ => http.post(uri, headers: headers, body: jsonEncode(body ?? {})),
    }
        .timeout(const Duration(seconds: 15));
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    if (response.statusCode != 200) {
      throw Exception(data['detail'] is String ? data['detail'] : 'Server error');
    }
    return data;
  }

  /// {'number': '+60...' or null, 'verified': bool}
  static Future<Map<String, dynamic>> mine() => _call('GET', 'phone/me');

  static Future<void> remove() => _call('DELETE', 'phone/me');

  /// Development only (the server must allow it).
  static Future<Map<String, dynamic>> saveUnverified(String number) =>
      _call('POST', 'phone/unverified', {'number': number});

  /// Step 1: Firebase sends an SMS. Returns the verification id, or null if Android
  /// verified the number by itself (then the number is already linked).
  static Future<String?> sendCode(String number) {
    final done = Completer<String?>();
    FirebaseAuth.instance.verifyPhoneNumber(
      phoneNumber: number,
      timeout: const Duration(seconds: 60),
      verificationCompleted: (credential) async {
        try {
          await _link(credential);
          if (!done.isCompleted) done.complete(null);
        } catch (e) {
          if (!done.isCompleted) done.completeError(e);
        }
      },
      verificationFailed: (e) {
        if (!done.isCompleted) done.completeError(Exception(_explain(e)));
      },
      codeSent: (id, _) {
        if (!done.isCompleted) done.complete(id);
      },
      codeAutoRetrievalTimeout: (_) {},
    );
    return done.future;
  }

  /// Step 2: the code from the SMS.
  static Future<void> confirmCode(String verificationId, String code) =>
      _link(PhoneAuthProvider.credential(
          verificationId: verificationId, smsCode: code.trim()));

  static Future<void> _link(PhoneAuthCredential credential) async {
    final user = FirebaseAuth.instance.currentUser!;
    try {
      if (user.phoneNumber == null) {
        await user.linkWithCredential(credential);
      } else {
        await user.updatePhoneNumber(credential);
      }
    } on FirebaseAuthException catch (e) {
      throw Exception(_explain(e));
    }
    await user.getIdToken(true); // the token must now contain the number
    await _call('POST', 'phone/verified');
  }

  static String _explain(FirebaseAuthException e) => switch (e.code) {
        'credential-already-in-use' || 'account-exists-with-different-credential' =>
          'This number is already registered to another account.',
        'invalid-verification-code' => 'Wrong code. Please try again.',
        'invalid-phone-number' => 'This is not a valid phone number.',
        'too-many-requests' => 'Too many tries. Please wait and try again later.',
        'billing-not-enabled' || 'operation-not-allowed' =>
          'SMS verification is not switched on for this Firebase project.',
        _ => e.message ?? 'Verification failed.',
      };
}
