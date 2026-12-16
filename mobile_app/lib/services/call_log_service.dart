import 'dart:async';

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';

/// The signed-in user's own call logs.
///
/// One Firestore listener for the whole app, shared by the call history and the reports screen.
/// Firestore bills a new listener for every matching log, so a listener per screen (made again on
/// every tab switch or rebuild) read the user's whole history each time. This one is opened once per
/// signed-in account; after its first snapshot only changed logs are read. A screen that opens later
/// gets the latest snapshot at once.
class CallLogService {
  static String? _key;
  static StreamSubscription<QuerySnapshot<Map<String, dynamic>>>? _sub;
  static QuerySnapshot<Map<String, dynamic>>? _latest;
  static Object? _error;
  static Stream<QuerySnapshot<Map<String, dynamic>>>? _shared;
  static final _updates =
      StreamController<QuerySnapshot<Map<String, dynamic>>>.broadcast();

  /// The same stream for the same account, so a rebuilt StreamBuilder does not listen again.
  static Stream<QuerySnapshot<Map<String, dynamic>>> ownLogs() {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) {
      _stop();
      return const Stream.empty();
    }
    final email = user.email;
    // Matching by email also finds logs saved before ownerUid existed.
    final byEmail = email != null && user.emailVerified;
    final key = byEmail ? 'email:$email' : 'uid:${user.uid}';
    if (key != _key || _shared == null) {
      _stop();
      _key = key;
      final logs = FirebaseFirestore.instance.collection('call_logs');
      final query = byEmail
          ? logs.where('userEmail', isEqualTo: email)
          : logs.where('ownerUid', isEqualTo: user.uid);
      _sub = query.snapshots().listen((s) {
        _latest = s;
        _error = null;
        _updates.add(s);
      }, onError: (Object e) {
        _error = e;
        _updates.addError(e);
        _key = null; // a listener that failed has ended: the next screen opens a new one
      });
      _shared = Stream.multi((out) {
        if (_latest != null) {
          out.add(_latest!);
        } else if (_error != null) {
          out.addError(_error!);
        }
        final sub = _updates.stream.listen(out.add, onError: out.addError);
        out.onCancel = sub.cancel;
      });
    }
    return _shared!;
  }

  static void _stop() {
    _sub?.cancel();
    _sub = null;
    _key = null;
    _latest = null;
    _error = null;
    _shared = null;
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
