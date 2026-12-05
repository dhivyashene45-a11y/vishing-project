import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Developer tools (Recording checklist, Simulated AI caller, numbers without SMS check)
/// are shown in debug builds, or when "Developer mode" is on in Settings.
class DevMode {
  static const key = 'developer_mode';

  static Future<bool> isOn() async {
    if (kDebugMode) return true;
    return (await SharedPreferences.getInstance()).getBool(key) ?? false;
  }
}
