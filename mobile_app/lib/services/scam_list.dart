import 'dart:convert';

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../config/app_config.dart';
import '../utils/phone_format.dart';
import 'api_error.dart';
import 'phone_service.dart';
import 'voip/voip_api.dart';

/// One number on the investigator blocklist (as the phone gets it: no reason, no investigator).
class FlaggedNumber {
  final String number;
  final String? caseId;
  const FlaggedNumber(this.number, this.caseId);

  /// Shown in the call history and stored as the call log's terminationReason.
  String get blockedReason =>
      'Blocked: flagged by investigator${caseId == null ? '' : ' ($caseId)'}';

  Map<String, dynamic> toJson() => {'number': number, 'caseId': caseId};
}

/// Investigator blocklist on this phone (GET /api/v1/numbers/flagged).
///
/// Stored in shared_preferences as JSON strings, which VishingCallScreeningService reads from
/// FlutterSharedPreferences ("flutter." prefix) to reject SIM calls before they ring:
///   scam_numbers   [{"number": "+60...", "caseId": "VS-2026-0001"}]
///   scam_allowed   ["+60..."]   numbers this user chose to allow anyway (this phone only)
///   own_number     "+60..."     this phone's own number: an entry matching it is never applied
class ScamList {
  static const listKey = 'scam_numbers';
  static const allowedKey = 'scam_allowed';
  static const ownKey = 'own_number';
  static const syncedKey = 'scam_numbers_synced_at';
  static const syncEvery = Duration(hours: 24);

  // ------------------------------------------------------------ pure helpers (unit-tested)
  static List<FlaggedNumber> parse(String? json) {
    try {
      final list = jsonDecode(json ?? '[]') as List;
      return [
        for (final x in list)
          if (x is Map && x['number'] is String)
            // stored in E.164, the format SIM screening and the in-app check compare in
            FlaggedNumber(normalizePhone(x['number'] as String) ?? x['number'] as String,
                x['caseId'] as String?)
      ];
    } catch (_) {
      return const [];
    }
  }

  static Set<String> parseAllowed(String? json) {
    try {
      return {
        for (final x in jsonDecode(json ?? '[]') as List)
          if (x is String) normalizePhone(x) ?? x
      };
    } catch (_) {
      return {};
    }
  }

  /// The list without entries that are the phone's own number ([own]: null or blank = unknown).
  static List<FlaggedNumber> withoutOwn(List<FlaggedNumber> list, String? own) {
    final o = own == null ? null : normalizePhone(own);
    if (o == null) return list;
    return [for (final e in list) if (normalizePhone(e.number) != o) e];
  }

  /// The blocklist entry for [number], unless this user allowed it or it is the phone's own
  /// number ([own]). Formats do not matter.
  static FlaggedNumber? match(
      List<FlaggedNumber> list, Set<String> allowed, String number, {String? own}) {
    final n = normalizePhone(number);
    if (n == null || allowed.any((a) => (normalizePhone(a) ?? a) == n)) return null;
    if (own != null && normalizePhone(own) == n) return null;
    for (final e in list) {
      if (normalizePhone(e.number) == n) return e;
    }
    return null;
  }

  static bool due(int? syncedAtMs, DateTime now) =>
      syncedAtMs == null ||
      now.difference(DateTime.fromMillisecondsSinceEpoch(syncedAtMs)) >= syncEvery;

  // ------------------------------------------------------------ storage and sync
  static Future<SharedPreferences> _prefs() async {
    final p = await SharedPreferences.getInstance();
    await p.reload(); // the screening service and other isolates write these too
    return p;
  }

  /// When the list was last downloaded, or null if never.
  static Future<DateTime?> lastSynced() async {
    final ms = (await _prefs()).getInt(syncedKey);
    return ms == null ? null : DateTime.fromMillisecondsSinceEpoch(ms);
  }

  /// Number of numbers stored on this phone.
  static Future<int> count() async => parse((await _prefs()).getString(listKey)).length;

  static Future<bool>? _running;

  /// Downloads the list if it is older than a day, or always with [force] (app open, app resumed,
  /// "Sync now"). Keeps the old list on errors. Returns true when the list was downloaded.
  static Future<bool> syncIfDue({bool force = false, String why = 'timer'}) =>
      _running ??= _sync(force, why).whenComplete(() => _running = null);

  static Future<bool> _sync(bool force, String why) async {
    try {
      final p = await _prefs();
      if (!force && !due(p.getInt(syncedKey), DateTime.now())) return false;
      if (Firebase.apps.isEmpty) await Firebase.initializeApp();
      if (FirebaseAuth.instance.currentUser == null) {
        debugPrint('[VS] investigator blocklist not synced ($why): not signed in');
        return false;
      }
      final r = await http.get(
        Uri.parse('${AppConfig.backendBaseUrl}/api/v1/numbers/flagged'),
        headers: {'Authorization': 'Bearer ${await VoipApi.idToken()}'},
      ).timeout(const Duration(seconds: 15));
      final body = checkedJson(r);
      final all = parse(jsonEncode(body['numbers'] ?? []));
      final own = await _refreshOwnNumber(p);
      final list = withoutOwn(all, own);
      await p.setString(listKey, jsonEncode([for (final e in list) e.toJson()]));
      await p.setInt(syncedKey, DateTime.now().millisecondsSinceEpoch);
      // Only the count is logged and shown (Settings), never the numbers.
      debugPrint('[VS] investigator blocklist synced ($why): ${list.length} numbers'
          '${all.length == list.length ? '' : ' (own number left out)'}');
      return true;
    } catch (e) {
      debugPrint('[VS] investigator blocklist not synced ($why): $e');
      return false;
    }
  }

  /// This phone's own number: the verified Firebase number, else the one saved on the server.
  /// Saved for VishingCallScreeningService ("flutter.own_number"); the old value is kept on errors.
  static Future<String?> _refreshOwnNumber(SharedPreferences p) async {
    String? own = FirebaseAuth.instance.currentUser?.phoneNumber;
    if (own == null || own.isEmpty) {
      try {
        own = (await PhoneService.mine())['number'] as String?;
      } catch (e) {
        debugPrint('[VS] own number not read: $e');
        return p.getString(ownKey);
      }
    }
    final n = own == null ? null : normalizePhone(own);
    if (n == null) {
      await p.remove(ownKey);
    } else {
      await p.setString(ownKey, n);
    }
    return n;
  }

  static Future<FlaggedNumber?> lookup(String number) async {
    final p = await _prefs();
    final list = parse(p.getString(listKey));
    final hit = match(list, parseAllowed(p.getString(allowedKey)), number,
        own: p.getString(ownKey) ?? FirebaseAuth.instance.currentUser?.phoneNumber);
    final at = p.getInt(syncedKey);
    debugPrint('[VS] blocklist check: $number = ${normalizePhone(number)}; '
        '${list.length} numbers on this phone (synced '
        '${at == null ? 'never' : DateTime.fromMillisecondsSinceEpoch(at)}); '
        'on the list: ${hit != null}');
    return hit;
  }

  /// "Allow this number": calls from it ring again on this phone only.
  static Future<void> allow(String number) async {
    final p = await _prefs();
    final allowed = parseAllowed(p.getString(allowedKey))
      ..add(normalizePhone(number) ?? number);
    await p.setString(allowedKey, jsonEncode(allowed.toList()));
  }

  static Future<bool> isAllowed(String number) async {
    final p = await _prefs();
    return parseAllowed(p.getString(allowedKey)).contains(normalizePhone(number) ?? number);
  }

  /// Call log for an in-app call this phone refused (same shape as a blocked SIM call).
  static Future<void> logBlockedCall(String number, FlaggedNumber hit) async {
    final user = FirebaseAuth.instance.currentUser;
    if (user == null) return;
    try {
      await FirebaseFirestore.instance.collection('call_logs').add({
        'ownerUid': user.uid,
        'userEmail': user.email,
        'phone_number': number,
        'contact_name': 'Unknown Caller',
        'status': 'High',
        'isSpoofed': false,
        'contact_type': 'Unknown',
        'confidenceScore': 0,
        'terminationReason': '${hit.blockedReason} - in-app call refused',
        'direction': 'incoming',
        'preCallRisk': {
          'level': 'high',
          'reasons': ['Flagged by investigator.'],
          'source': 'phone',
        },
        'timestamp': FieldValue.serverTimestamp(),
      });
    } catch (e) {
      debugPrint('[VS] blocked call not logged: $e');
    }
  }
}
