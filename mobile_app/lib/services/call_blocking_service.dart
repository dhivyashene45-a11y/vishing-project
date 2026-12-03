import 'dart:developer' as developer;
import 'package:flutter/services.dart';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';

class CallBlockingService {
  static const MethodChannel _channel =
      MethodChannel('com.example.vishing_shield/role');

  /// Each user has their own list.
  static CollectionReference<Map<String, dynamic>> _blockedNumbers() =>
      FirebaseFirestore.instance
          .collection('users')
          .doc(FirebaseAuth.instance.currentUser!.uid)
          .collection('blocked_numbers');

  /// Prompts Android system to set Vishing Shield as the default Call Screening App
  static Future<void> requestCallScreeningRole() async {
    try {
      await _channel.invokeMethod('requestRole');
    } on PlatformException catch (e) {
      developer.log(
        'Error requesting call screening role: ${e.message}',
        name: 'CallBlockingService',
        error: e,
      );
    }
  }

  /// Fetches threat numbers from Firestore 'blocked_numbers' collection
  /// and syncs them to native Android SharedPreferences for instant pre-call interception.
  static Future<void> syncBlacklistToNative() async {
    try {
      final snapshot =
          await _blockedNumbers().get();

      final List<String> blacklistedNumbers = snapshot.docs
          .map((doc) => doc.data()['phoneNumber'] as String? ?? '')
          .where((number) => number.isNotEmpty)
          .toList();

      await _channel.invokeMethod('updateBlacklist', {
        'numbers': blacklistedNumbers,
      });
      developer.log(
        'Successfully synced ${blacklistedNumbers.length} blocked numbers to Android native layer.',
        name: 'CallBlockingService',
      );
    } on PlatformException catch (e) {
      developer.log(
        'Failed to sync blacklist: ${e.message}',
        name: 'CallBlockingService',
        error: e,
      );
    } catch (e) {
      developer.log(
        'Firestore sync error: $e',
        name: 'CallBlockingService',
        error: e,
      );
    }
  }

  /// Manually block and store a malicious/spoofed number into Firestore & Android cache
  static Future<void> blockNumber({
    required String phoneNumber,
    required String reason,
    required String riskLevel,
    double confidenceScore = 1.0,
  }) async {
    await _blockedNumbers().add({
      'phoneNumber': phoneNumber,
      'reason': reason,
      'riskLevel': riskLevel,
      'confidenceScore': confidenceScore,
      'addedAt': FieldValue.serverTimestamp(),
      'isAutoBlocked': true,
    });

    await syncBlacklistToNative();
  }
}
