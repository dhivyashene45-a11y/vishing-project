import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'call_stream_processor.dart';

class VishingTaskHandler extends TaskHandler {
  static const MethodChannel _roleChannel =
      MethodChannel('com.example.vishing_shield/role');

  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {
    CallStreamProcessor.initializeListener();
  }

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp) async {
    CallStreamProcessor.dispose();
  }

  static Future<void> _initializeNotifications(
      FlutterLocalNotificationsPlugin plugin) async {
    const AndroidInitializationSettings initializationSettingsAndroid =
        AndroidInitializationSettings('ic_stat_shield');
    const InitializationSettings initializationSettings =
        InitializationSettings(android: initializationSettingsAndroid);

    await plugin.initialize(initializationSettings);
  }

  static Future<void> showVoiceNotification(String title, String text,
      {bool warning = false}) async {
    final FlutterLocalNotificationsPlugin plugin =
        FlutterLocalNotificationsPlugin();
    await _initializeNotifications(plugin);
    await plugin.show(
      998, // 997: pre-call risk alert, 999: blocked call
      title,
      text,
      NotificationDetails(
        android: AndroidNotificationDetails(
          warning ? 'spam_calls_channel' : 'voice_check_channel',
          warning ? 'Suspicious Call Alerts' : 'Voice check information',
          importance: warning ? Importance.max : Importance.defaultImportance,
          priority: warning ? Priority.high : Priority.defaultPriority,
          icon: 'ic_stat_shield',
          color: const Color(0xFF6200EE), // AppTheme.accent
          styleInformation: BigTextStyleInformation(text),
        ),
      ),
    );
  }

  static Future<Map<String, dynamic>> checkContact(
      String incomingNumber) async {
    try {
      if (incomingNumber == 'Unknown' ||
          incomingNumber == 'Unknown Number' ||
          incomingNumber.isEmpty) {
        return {'isContact': false, 'name': 'Unknown Caller'};
      }

      if (!await Permission.contacts.isGranted) {
        return {'isContact': false, 'name': 'Unknown Caller'};
      }

      final String? contactName = await _roleChannel.invokeMethod<String>(
        'lookupContactName',
        {'phoneNumber': incomingNumber},
      );

      if (contactName != null && contactName.isNotEmpty) {
        return {'isContact': true, 'name': contactName};
      }
    } catch (e) {
      debugPrint("Contact lookup error: $e");
    }
    return {'isContact': false, 'name': 'Unknown Caller'};
  }
}

@pragma('vm:entry-point')
void startCallback() {
  FlutterForegroundTask.setTaskHandler(VishingTaskHandler());
}