class User {
  final int id;
  final String username;
  final String email;
  final String? phoneNumber;
  final String role;
  final bool mfaEnabled;

  User({
    required this.id,
    required this.username,
    required this.email,
    this.phoneNumber,
    this.role = 'user',
    this.mfaEnabled = false,
  });

  factory User.fromJson(Map<String, dynamic> json) {
    return User(
      id: json['id'] ?? json['user_id'] ?? 0,
      username: json['username'] ?? '',
      email: json['email'] ?? '',
      phoneNumber: json['phone_number'],
      role: json['role'] ?? 'user',
      mfaEnabled: json['mfa_enabled'] ?? false,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'username': username,
      'email': email,
      'phone_number': phoneNumber,
      'role': role,
      'mfa_enabled': mfaEnabled,
    };
  }
}

class AuthResponse {
  final bool success;
  final String? message;
  final String? token;
  final User? user;
  final bool? isMfaEnabled;
  final int? userId;
  final String? secret;

  AuthResponse({
    required this.success,
    this.message,
    this.token,
    this.user,
    this.isMfaEnabled,
    this.userId,
    this.secret,
  });
}
