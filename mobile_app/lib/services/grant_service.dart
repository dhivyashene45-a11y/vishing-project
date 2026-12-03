import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import '../config/app_config.dart';

/// The user's own choice to share call logs with the investigator.
/// Only the user can write this (see firestore.rules).
class GrantService {
  static DocumentReference<Map<String, dynamic>>? _doc() {
    final uid = FirebaseAuth.instance.currentUser?.uid;
    return uid == null
        ? null
        : FirebaseFirestore.instance.collection('access_grants').doc(uid);
  }

  static Future<bool> isSharing() async {
    final snapshot = await _doc()?.get();
    return snapshot?.data()?['granted'] == true;
  }

  static Future<void> setSharing(bool granted) async {
    final user = FirebaseAuth.instance.currentUser;
    final doc = _doc();
    if (user == null || doc == null) {
      throw StateError('Please sign in first.');
    }
    await doc.set({
      'granted': granted,
      'userEmail': user.email,
      'investigatorEmail': AppConfig.investigatorEmail,
      'updatedAt': FieldValue.serverTimestamp(),
    });
  }
}
