import 'dart:async';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:phone_state/phone_state.dart';
import 'vishing_task_handler.dart';

/// Normal SIM calls: log each answered call with its pre-call risk (Module 1).
///
/// There is no voice check on SIM calls. Android gives call audio only to system apps, and the
/// old speakerphone workaround (phone microphone picking up the loudspeaker) was not reliable.
/// The AI-voice check (Module 2) runs on in-app (Vishing Shield) calls only.
/// The pre-call risk itself is worked out by VishingCallScreeningService while the phone rings.
class CallStreamProcessor {
  static const MethodChannel _roleChannel =
      MethodChannel('com.example.vishing_shield/role');

  static const String simReason =
      'SIM call: voice check runs on Vishing Shield calls only.';

  static StreamSubscription<PhoneState>? _phoneStateSubscription;
  static bool _isCallActive = false;
  static DateTime? _lastCallHandledTime;
  static bool _sawIncomingRing = false;

  /// Pre-call risk of the current SIM call, from VishingCallScreeningService (null if none).
  static Map<String, dynamic>? _preCallRisk;

  static void initializeListener() {
    _phoneStateSubscription?.cancel();
    _phoneStateSubscription =
        PhoneState.stream.listen((PhoneState state) async {
      if (state.status == PhoneStateStatus.CALL_INCOMING) {
        _sawIncomingRing = true;
      }
      if (state.status == PhoneStateStatus.CALL_STARTED) {
        if (_isCallActive) return;
        if (_lastCallHandledTime != null &&
            DateTime.now().difference(_lastCallHandledTime!).inSeconds < 15) {
          return;
        }
        _isCallActive = true;
        _lastCallHandledTime = DateTime.now();

        if (Firebase.apps.isEmpty) {
          await Firebase.initializeApp();
        }
        await Future.delayed(const Duration(
            milliseconds: 700)); // let native screening write metadata

        final bool incoming = _sawIncomingRing;
        final metadata = await _resolveCallerMetadata(state);
        // The screening service has already logged outgoing calls it saw.
        if (!incoming && metadata['direction'] == 'OUTGOING') return;
        debugPrint('[VS] SIM call answered (${incoming ? 'incoming' : 'outgoing'}): '
            'logged with its pre-call risk, no voice check');
        await _logSimCall(
          phoneNumber: metadata['phoneNumber'] as String,
          contactName: metadata['contactName'] as String,
          direction: incoming ? 'incoming' : 'outgoing',
          reason: incoming ? simReason : 'Outgoing call: not analysed.',
        );
      } else if (state.status == PhoneStateStatus.CALL_ENDED ||
          state.status == PhoneStateStatus.NOTHING) {
        _isCallActive = false;
        _sawIncomingRing = false;
      }
    });
  }

  /// Caller number and contact, from the screening service (or Android's call log).
  static Future<Map<String, dynamic>> _resolveCallerMetadata(
      PhoneState state) async {
    String phoneNumber = (state.number != null && state.number!.isNotEmpty)
        ? state.number!
        : 'Unknown Number';
    String contactName = 'Unknown Caller';
    bool isSavedContact = false;
    String direction = '';

    _preCallRisk = null;
    try {
      final Map<dynamic, dynamic>? meta =
          await _roleChannel.invokeMethod('getLatestCallMetadata');
      if (meta != null) {
        final risk = meta['pre_call_risk'];
        if (risk is Map) {
          _preCallRisk = Map<String, dynamic>.from(risk);
        }
        final n = (meta['phone_number'] ?? '').toString();
        final c = (meta['contact_name'] ?? '').toString();
        if (n.isNotEmpty && n != 'Unknown' && n != 'Unknown Number') {
          phoneNumber = n;
        }
        if (c.isNotEmpty && c != 'Unknown Caller') {
          contactName = c;
        }
        isSavedContact = meta['is_saved_contact'] == true;
      }
    } catch (e) {
      debugPrint('Native metadata lookup fallback: $e');
    }

    try {
      final doc = await FirebaseFirestore.instance
          .collection('users')
          .doc(FirebaseAuth.instance.currentUser?.uid ?? 'signed-out')
          .collection('state')
          .doc('latest_call')
          .get();
      final data = doc.data();
      final ts = data?['timestamp'] as Timestamp?;
      if (data != null &&
          ts != null &&
          DateTime.now().difference(ts.toDate()).inSeconds <= 60) {
        final n = (data['phone_number'] ?? '').toString();
        final c = (data['contact_name'] ?? '').toString();
        if (phoneNumber == 'Unknown Number' && n.isNotEmpty && n != 'Unknown') {
          phoneNumber = n;
        }
        if (contactName == 'Unknown Caller' &&
            c.isNotEmpty &&
            c != 'Unknown Caller') {
          contactName = c;
        }
        direction = (data['direction'] ?? '').toString();
        if (data['is_saved_contact'] == true) isSavedContact = true;
      }
    } catch (_) {}

    if (!isSavedContact &&
        phoneNumber != 'Unknown Number' &&
        phoneNumber != 'Unknown') {
      final check = await VishingTaskHandler.checkContact(phoneNumber);
      if (check['isContact'] == true) {
        contactName = check['name'].toString();
      }
    }
    return {
      'phoneNumber': phoneNumber,
      'contactName': contactName,
      'direction': direction,
    };
  }

  static Future<void> _logSimCall({
    required String phoneNumber,
    required String contactName,
    required String direction,
    required String reason,
  }) async {
    try {
      final user = FirebaseAuth.instance.currentUser;
      if (user == null) {
        debugPrint('Not signed in: SIM call not logged.');
        return;
      }
      await FirebaseFirestore.instance.collection('call_logs').add({
        'ownerUid': user.uid,
        'userEmail': user.email,
        'phone_number': phoneNumber,
        'contact_name': contactName,
        'status': 'Not analysed',
        'isSpoofed': false,
        'contact_type':
            contactName == 'Unknown Caller' ? 'Unknown' : 'Saved Contact',
        'confidenceScore': 0,
        'terminationReason': reason,
        'analysesCount': 0,
        'direction': direction,
        if (direction == 'incoming' && _preCallRisk != null)
          'preCallRisk': _preCallRisk,
        'timestamp': FieldValue.serverTimestamp(),
      });
    } catch (e) {
      debugPrint('Failed to log SIM call: $e');
    }
  }

  static Future<void> dispose() async {
    _isCallActive = false;
    await _phoneStateSubscription?.cancel();
  }
}
