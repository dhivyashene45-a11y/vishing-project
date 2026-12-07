import 'dart:convert';

import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:http/http.dart' as http;

/// Same text as the backend's HTTP 503 when the Firestore daily quota is used up.
const quotaMessage = 'Daily database quota reached, try again later';

/// The backend's own message ("detail") when it sent one, otherwise [fallback].
String apiErrorMessage(http.Response r, [String? fallback]) {
  try {
    final data = jsonDecode(r.body);
    if (data is Map && data['detail'] is String) return data['detail'] as String;
  } catch (_) {
    // not JSON (e.g. a proxy error page)
  }
  return fallback ?? 'Server error ${r.statusCode}';
}

/// Decoded JSON body, or an Exception with the backend's message.
Map<String, dynamic> checkedJson(http.Response r, [String? fallback]) {
  if (r.statusCode != 200) throw Exception(apiErrorMessage(r, fallback));
  return jsonDecode(r.body) as Map<String, dynamic>;
}

/// For errors from Firestore read or written directly by the app.
String firestoreErrorMessage(Object? error, String fallback) =>
    error is FirebaseException && error.code == 'resource-exhausted'
        ? quotaMessage
        : fallback;
