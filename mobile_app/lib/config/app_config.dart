/// The one place for app settings. No secrets here.
class AppConfig {
  /// Shown in Settings (keep in step with pubspec.yaml).
  static const String appVersion = '1.0.0';

  /// FastAPI backend. On Wi-Fi use your PC's IP address.
  /// With `adb reverse tcp:8000 tcp:8000` use http://127.0.0.1:8000
  static const String backendBaseUrl = 'http://10.180.122.216:8000';

  /// The investigator that users can choose to share their call logs with.
  static const String investigatorEmail = 'vishingshield.forensics@gmail.com';
}
