import 'package:permission_handler/permission_handler.dart' as ph;

class PermissionService {
  Future<bool> requestAllPermissions() async {
    final permissions = [
      ph.Permission.phone,
      ph.Permission.microphone,
      ph.Permission.notification,
    ];

    final statuses = await permissions.request();
    return statuses.values.every((status) => status.isGranted);
  }

  Future<bool> hasAllPermissions() async {
    final permissions = [
      ph.Permission.phone,
      ph.Permission.microphone,
      ph.Permission.notification,
    ];

    final statuses = await Future.wait(permissions.map((p) => p.status));
    return statuses.every((s) => s.isGranted);
  }

  Future<void> openSettings() async {
    await ph.openAppSettings();
  }
}
