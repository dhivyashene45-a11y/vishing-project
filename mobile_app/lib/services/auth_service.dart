import 'package:http/http.dart' as http;
import 'dart:convert';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import '../config/app_config.dart';
import '../models/auth_model.dart';

class AuthService {
  // Use 10.0.2.2 for Android Emulator testing (Use your PC IP if testing on a physical device)
  static const String baseUrl = '${AppConfig.backendBaseUrl}/api/v1/auth';
  final FlutterSecureStorage _storage = const FlutterSecureStorage();

  Future<AuthResponse> register({
    required String username,
    required String email,
    required String password,
    required String phoneNumber,
  }) async {
    try {
      final response = await http.post(
        Uri.parse('$baseUrl/register'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode({
          'username': username,
          'email': email,
          'password': password,
          'phone_number': phoneNumber,
        }),
      );

      final data = json.decode(response.body);
      if (response.statusCode == 200 && data['success'] == true) {
        if (data['mfa_secret'] != null) {
          await _storage.write(key: 'mfa_secret', value: data['mfa_secret']);
        }
        return AuthResponse(
          success: true,
          message: data['message'],
          userId: data['user_id'],
          secret: data['mfa_secret'],
          user: User.fromJson(
              {'id': data['user_id'], 'username': username, 'email': email}),
        );
      } else {
        return AuthResponse(
          success: false,
          message: data['detail'] ?? 'Registration failed',
        );
      }
    } catch (e) {
      return AuthResponse(
        success: false,
        message: 'Network error: $e',
      );
    }
  }

  Future<AuthResponse> login({
    required String email,
    required String password,
  }) async {
    try {
      final response = await http.post(
        Uri.parse('$baseUrl/login'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode({
          'email': email,
          'password': password,
        }),
      );

      final data = json.decode(response.body);

      if (response.statusCode == 200) {
        final bool isMfaEnabled = data['is_mfa_enabled'] ?? false;
        final int? userId = data['user_id'] ??
            (data['user'] != null ? data['user']['id'] : null);
        final String? secret = data['secret'] ?? data['mfa_secret'];

        // If MFA is already set up and token is present, store tokens
        if (data['access_token'] != null) {
          await _storage.write(
              key: 'access_token', value: data['access_token']);
          await _storage.write(
              key: 'refresh_token', value: data['refresh_token']);
        }

        return AuthResponse(
          success: true,
          token: data['access_token'],
          isMfaEnabled: isMfaEnabled,
          userId: userId,
          secret: secret,
          message: data['message'],
          user: data['user'] != null ? User.fromJson(data['user']) : null,
        );
      } else {
        return AuthResponse(
          success: false,
          message: data['detail'] ?? 'Login failed',
        );
      }
    } catch (e) {
      return AuthResponse(
        success: false,
        message: 'Network error: $e',
      );
    }
  }

  Future<AuthResponse> verifyMFA({
    required int userId,
    required String code,
  }) async {
    try {
      final response = await http.post(
        Uri.parse('$baseUrl/verify-mfa'),
        headers: {'Content-Type': 'application/json'},
        body: json.encode({
          'user_id': userId,
          'code': code,
        }),
      );

      final data = json.decode(response.body);

      if (response.statusCode == 200 &&
          (data['status'] == 'success' || data['success'] == true)) {
        if (data['access_token'] != null) {
          await _storage.write(
              key: 'access_token', value: data['access_token']);
          await _storage.write(
              key: 'refresh_token', value: data['refresh_token']);
        }

        return AuthResponse(
          success: true,
          token: data['access_token'],
          user: data['user'] != null ? User.fromJson(data['user']) : null,
        );
      } else {
        return AuthResponse(
          success: false,
          message: data['detail'] ?? 'MFA verification failed',
        );
      }
    } catch (e) {
      return AuthResponse(
        success: false,
        message: 'Network error: $e',
      );
    }
  }

  Future<bool> isLoggedIn() async {
    final token = await _storage.read(key: 'access_token');
    return token != null;
  }

  Future<String?> getAccessToken() async {
    return await _storage.read(key: 'access_token');
  }

  Future<void> logout() async {
    await _storage.delete(key: 'access_token');
    await _storage.delete(key: 'refresh_token');
    await _storage.delete(key: 'mfa_secret');
  }
}
