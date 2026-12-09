import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'dart:async';

import 'call_stream_processor.dart';
import 'scam_list.dart';

class VishingTaskHandler extends TaskHandler {
  static const MethodChannel _roleChannel =
      MethodChannel('com.example.vishing_shield/role');

  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {
    CallStreamProcessor.initializeListener();
    // Keeps the investigator blocklist fresh (daily) while protection runs, even with the app closed.
    ScamList.syncIfDue(why: 'protection service start');
    _blocklistTimer = Timer.periodic(
        const Duration(hours: 1), (_) => ScamList.syncIfDue(why: 'daily'));
  }

  Timer? _blocklistTimer;

  @override
  void onRepeatEvent(DateTime timestamp) {}

  @override
  Future<void> onDestroy(DateTime timestamp) async {
    _blocklistTimer?.cancel();
    CallStreamProcessor.dispose();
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