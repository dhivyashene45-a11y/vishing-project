import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:vishing_app/services/api_error.dart';

void main() {
  test('the backend quota message (HTTP 503) is shown as it is', () {
    final r = http.Response(
        '{"detail": "Daily database quota reached, try again later"}', 503);
    expect(apiErrorMessage(r), quotaMessage);
    expect(() => checkedJson(r),
        throwsA(predicate((e) => e.toString().contains(quotaMessage))));
  });

  test('a reply that is not JSON gives the fallback, not a crash', () {
    final r = http.Response('Internal Server Error', 500);
    expect(apiErrorMessage(r), 'Server error 500');
    expect(apiErrorMessage(r, 'Could not save.'), 'Could not save.');
  });

  test('a good reply is decoded', () {
    expect(checkedJson(http.Response('{"ok": true}', 200)), {'ok': true});
  });

  test('Firestore read directly by the app: quota gives the same message', () {
    expect(
        firestoreErrorMessage(
            FirebaseException(plugin: 'cloud_firestore', code: 'resource-exhausted'),
            'Call logs could not be loaded.'),
        quotaMessage);
    expect(
        firestoreErrorMessage(
            FirebaseException(plugin: 'cloud_firestore', code: 'unavailable'),
            'Call logs could not be loaded.'),
        'Call logs could not be loaded.');
  });
}
