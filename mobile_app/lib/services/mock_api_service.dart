import 'package:flutter/material.dart';

class MockApiService extends ChangeNotifier {
  bool isConnected = true;
  String? errorMessage;

  // Mock risk scores for different numbers
  final Map<String, Map<String, dynamic>> _mockRiskData = {
    '+60123456789': {
      'risk_score': 85,
      'risk_label': 'High',
      'risk_color': 'red',
      'source': 'Truecaller + MCMC DB',
      'reports': 42,
    },
    '+60119876543': {
      'risk_score': 95,
      'risk_label': 'High',
      'risk_color': 'red',
      'source': 'MCMC Scam Database',
      'reports': 156,
    },
    '+60312345678': {
      'risk_score': 15,
      'risk_label': 'Low',
      'risk_color': 'green',
      'source': 'Truecaller',
      'reports': 0,
    },
    '+60105551234': {
      'risk_score': 65,
      'risk_label': 'Medium',
      'risk_color': 'amber',
      'source': 'Community Reports',
      'reports': 8,
    },
  };

  final List<Map<String, dynamic>> _mockHistory = [
    {
      'id': '1',
      'phone_number': '+60123456789',
      'risk_score': 85,
      'risk_label': 'High',
      'timestamp':
          DateTime.now().subtract(const Duration(minutes: 5)).toIso8601String(),
      'verdict': 'Synthetic',
      'confidence': 0.92,
    },
    {
      'id': '2',
      'phone_number': '+60312345678',
      'risk_score': 15,
      'risk_label': 'Low',
      'timestamp':
          DateTime.now().subtract(const Duration(hours: 2)).toIso8601String(),
      'verdict': 'Human',
      'confidence': 0.88,
    },
    {
      'id': '3',
      'phone_number': '+60119876543',
      'risk_score': 95,
      'risk_label': 'High',
      'timestamp':
          DateTime.now().subtract(const Duration(days: 1)).toIso8601String(),
      'verdict': 'Synthetic',
      'confidence': 0.96,
    },
    {
      'id': '4',
      'phone_number': '+60105551234',
      'risk_score': 65,
      'risk_label': 'Medium',
      'timestamp':
          DateTime.now().subtract(const Duration(days: 2)).toIso8601String(),
      'verdict': 'Human',
      'confidence': 0.71,
    },
    {
      'id': '5',
      'phone_number': '+60167890123',
      'risk_score': 30,
      'risk_label': 'Low',
      'timestamp':
          DateTime.now().subtract(const Duration(days: 3)).toIso8601String(),
      'verdict': 'Human',
      'confidence': 0.85,
    },
  ];

  Future<bool> checkHealth() async {
    await Future.delayed(const Duration(milliseconds: 300));
    return true;
  }

  Future<Map<String, dynamic>?> getRiskScore(String phoneNumber) async {
    await Future.delayed(const Duration(milliseconds: 500));

    if (_mockRiskData.containsKey(phoneNumber)) {
      return _mockRiskData[phoneNumber];
    }

    final random = DateTime.now().millisecondsSinceEpoch % 100;
    return {
      'risk_score': random.toDouble(),
      'risk_label': random > 70
          ? 'High'
          : random > 40
              ? 'Medium'
              : 'Low',
      'risk_color': random > 70
          ? 'red'
          : random > 40
              ? 'amber'
              : 'green',
      'source': 'Heuristic',
      'reports': 0,
    };
  }

  Future<Map<String, dynamic>?> predictAudio(String filePath) async {
    await Future.delayed(const Duration(milliseconds: 800));
    final isSynthetic = DateTime.now().millisecondsSinceEpoch % 2 == 0;
    return {
      'spoof_probability': isSynthetic ? 0.87 : 0.12,
      'verdict': isSynthetic ? 'Synthetic' : 'Human',
      'confidence': isSynthetic ? 0.87 : 0.88,
    };
  }

  List<Map<String, dynamic>> getMockHistory() {
    return _mockHistory;
  }
}
