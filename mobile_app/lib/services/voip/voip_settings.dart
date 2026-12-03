import 'package:shared_preferences/shared_preferences.dart';

class VoipSettings {
  static const _key = 'voip_detection_enabled';

  /// null = the user has not been asked yet.
  static Future<bool?> detectionEnabled() async =>
      (await SharedPreferences.getInstance()).getBool(_key);

  static Future<void> setDetectionEnabled(bool value) async =>
      (await SharedPreferences.getInstance()).setBool(_key, value);
}
