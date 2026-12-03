import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';

/// The signed-in user's own call logs.
class CallLogService {
  static Stream<QuerySnapshot<Map<String, dynamic>>> ownLogs() {
    final user = FirebaseAuth.instance.currentUser;
    final email = user?.email;
    if (user == null) {
      return const Stream.empty();
    }
    final logs = FirebaseFirestore.instance.collection('call_logs');
    // Matching by email also finds logs saved before ownerUid existed.
    return email != null && user.emailVerified
        ? logs.where('userEmail', isEqualTo: email).snapshots()
        : logs.where('ownerUid', isEqualTo: user.uid).snapshots();
  }

  /// Newest first. Sorted here so no extra Firestore index is needed.
  static List<QueryDocumentSnapshot<Map<String, dynamic>>> newestFirst(
      QuerySnapshot<Map<String, dynamic>> snapshot) {
    DateTime time(QueryDocumentSnapshot<Map<String, dynamic>> d) {
      final t = d.data()['timestamp'];
      return t is Timestamp ? t.toDate() : DateTime.now();
    }

    return snapshot.docs.toList()..sort((a, b) => time(b).compareTo(time(a)));
  }
}
