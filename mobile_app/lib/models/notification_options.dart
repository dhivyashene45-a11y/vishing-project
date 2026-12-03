import 'package:flutter_foreground_task/flutter_foreground_task.dart';

class AppForegroundConfig {
  static void initTask() {
    FlutterForegroundTask.init(
      androidNotificationOptions: AndroidNotificationOptions(
        channelId: 'vishing_detection_channel',
        channelName: 'Vishing Detection Service',
        channelDescription:
            'Monitors incoming call audio for voice cloning threats.',
        channelImportance: NotificationChannelImportance.HIGH,
        priority: NotificationPriority.HIGH,
      ),
      iosNotificationOptions: const IOSNotificationOptions(
        showNotification: true,
        playSound: false,
      ),
      foregroundTaskOptions: ForegroundTaskOptions(
        eventAction: ForegroundTaskEventAction.repeat(5000),
        autoRunOnBoot: true,
        allowWakeLock: true,
      ),
    );
  }
}
