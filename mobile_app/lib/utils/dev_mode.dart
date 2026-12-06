import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Developer tools (Recording checklist, Simulated AI caller, Simulated caller - batch,
/// numbers without SMS check, raw scores on the call screen).
///
/// Release builds: never shown (kReleaseMode is a compile-time constant, so the tools
/// cannot be reached). Debug and profile builds: shown after "Developer mode" is
/// unlocked by tapping the app version 7 times in Settings.
class DevMode {
  static const key = 'developer_mode';
  static const tapsToUnlock = 7;

  /// False in release builds; no setting can change that.
  static bool get available => !kReleaseMode;

  /// Last known value, for widgets that cannot wait (the call screen).
  static final ValueNotifier<bool> on = ValueNotifier(false);

  static Future<bool> isOn() async {
    if (!available) return false;
    final v = (await SharedPreferences.getInstance()).getBool(key) ?? false;
    on.value = v;
    return v;
  }

  static Future<void> set(bool value) async {
    if (!available) return;
    await (await SharedPreferences.getInstance()).setBool(key, value);
    on.value = value;
  }
}
