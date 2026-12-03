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
        AndroidInitializationSettings('@mipmap/ic_launcher');
    const InitializationSettings initializationSettings =
        InitializationSettings(android: initializationSettingsAndroid);

    await plugin.initialize(initializationSettings);
  }

  static Future<void> showSpamWarningNotification(
      String phoneNumber, double riskScore) async {
    final FlutterLocalNotificationsPlugin plugin =
        FlutterLocalNotificationsPlugin();
    await _initializeNotifications(plugin);

    const AndroidNotificationDetails androidDetails =
        AndroidNotificationDetails(
      'spam_calls_channel',
      'Suspicious Call Alerts',
      channelDescription: 'Warnings for detected vishing or spam calls',
      importance: Importance.max,
      priority: Priority.high,
      color: Color(0xFFEF4444),
      fullScreenIntent: true,
    );

    await plugin.show(
      999,
      '🚨 SUSPECTED SPAM / VISHING CALL',
      'Caller ($phoneNumber) flagged with ${(riskScore * 100).toStringAsFixed(1)}% risk. Tap to view report.',
      const NotificationDetails(android: androidDetails),
      payload: '/forensic_report',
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