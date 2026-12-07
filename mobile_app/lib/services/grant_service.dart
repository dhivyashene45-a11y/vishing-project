import 'dart:convert';

import 'package:http/http.dart' as http;
import '../config/app_config.dart';
import 'voip/voip_api.dart';

/// Sharing status shown in Settings.
class SharingStatus {
  final bool granted;
  final String investigatorEmail;

  /// 'none' (not sharing), 'pending', 'accepted' or 'rejected'.
  final String decision;
  final List<String> scope;

  /// Shared with an earlier investigator address; the current investigator cannot see it.
  final bool outdated;
  final String currentInvestigatorEmail;

  const SharingStatus(this.granted, this.investigatorEmail, this.decision,
      this.scope, this.outdated, this.currentInvestigatorEmail);

  factory SharingStatus.fromJson(Map<String, dynamic> j) => SharingStatus(
        j['granted'] == true,
        '${j['investigatorEmail'] ?? AppConfig.investigatorEmail}',
        '${j['decision'] ?? 'none'}',
        [for (final s in (j['scope'] as List? ?? [])) '$s'],
        j['outdated'] == true,
        '${j['currentInvestigatorEmail'] ?? AppConfig.investigatorEmail}',
      );

  /// One plain sentence for the user.
  String get text => !granted
      ? 'Off - the investigator cannot see your calls.'
      : outdated
          ? 'On, but shared with an old investigator address ($investigatorEmail). '
              'Turn sharing off and on again to share with $currentInvestigatorEmail.'
          : switch (decision) {
              'accepted' =>
                'On - $investigatorEmail can see your call logs and results.',
              'rejected' =>
                'On - the investigator declined this request. Turn it off and on to ask again.',
              _ => 'On - waiting for $investigatorEmail to accept.',
            };
}

/// The user's own choice to share call logs with the investigator (consent).
/// Changed only through the backend, which keeps a hashed history of every change
/// (firestore.rules no longer let the app write access_grants directly).
class GrantService {
  static Uri get _url =>
      Uri.parse('${AppConfig.backendBaseUrl}/api/v1/sharing');

  static Future<SharingStatus> status() async {
    final r = await http.get(_url, headers: {
      'Authorization': 'Bearer ${await VoipApi.idToken()}'
    }).timeout(const Duration(seconds: 15));
    return SharingStatus.fromJson(_check(r));
  }

  static Future<bool> isSharing() async => (await status()).granted;

  static Future<SharingStatus> setSharing(bool granted) async {
    final r = await http
        .post(_url,
            headers: {
              'Content-Type': 'application/json',
              'Authorization': 'Bearer ${await VoipApi.idToken()}',
            },
            body: jsonEncode({'granted': granted}))
        .timeout(const Duration(seconds: 15));
    return SharingStatus.fromJson(_check(r));
  }

  static Map<String, dynamic> _check(http.Response r) {
    final data = jsonDecode(r.body) as Map<String, dynamic>;
    if (r.statusCode != 200) {
      throw Exception(data['detail'] is String
          ? data['detail']
          : 'Server error ${r.statusCode}');
    }
    return data;
  }
}
