import 'dart:async';
import 'package:cloud_firestore/cloud_firestore.dart';
import 'package:flutter/material.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:permission_handler/permission_handler.dart';
import '../services/scam_list.dart';
import '../widgets/next_steps.dart';
import '../services/vishing_task_handler.dart';
import '../services/voip/voip_batch.dart';
import '../services/voip/voip_call.dart';
import '../theme/app_theme.dart';
import 'forensic_report_screen.dart'; // Reports tab
import 'settings_screen.dart'; // Settings tab
import 'tutorial_screen.dart';
import 'voip/in_call_screen.dart';
import 'voip/voip_consent.dart';
import 'voip/voip_home_screen.dart';
import 'call_history.dart'; // Import your real live CallHistoryScreen

class ContactSyncService {
  static Future<void> syncContactsToNative() async {
    // Native contact sync is handled by the platform layer when available.
    // This prevents the app from crashing if the service isn't present yet.
  }
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> with WidgetsBindingObserver {
  int _currentIndex = 0;

  final List<Widget> _screens = [
    const ShieldTabScreen(),
    const VoipHomeScreen(),
    const CallHistoryScreen(), // Uses the real Firestore-backed history screen
    const ForensicReportScreen(),
    const SettingsScreen(),
  ];

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _initializeProtectionAndSync();
    _incoming = VoipCall.incomingCalls().listen(_onIncoming,
        onError: (e) => debugPrint('[VS] incoming calls: $e'));
    // Investigator blocklist: always on app open and resume, then once a day while the app is open.
    ScamList.syncIfDue(force: true, why: 'app open');
    _blocklistTimer = Timer.periodic(
        const Duration(hours: 1), (_) => ScamList.syncIfDue(why: 'daily'));
    // First launch: the 3-screen tutorial (skippable; Settings opens it again).
    WidgetsBinding.instance
        .addPostFrameCallback((_) => TutorialScreen.showIfFirstLaunch(context));
  }

  Timer? _blocklistTimer;

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      ScamList.syncIfDue(force: true, why: 'app resumed');
    }
  }

  StreamSubscription<QuerySnapshot<Map<String, dynamic>>>? _incoming;
  final Set<String> _seenCalls = {};

  /// Shows the incoming call screen. Works while the app is open.
  void _onIncoming(QuerySnapshot<Map<String, dynamic>> snapshot) {
    for (final doc in snapshot.docs) {
      final created = doc.data()['createdAt'];
      if (created is! Timestamp || !_seenCalls.add(doc.id)) continue;
      final age = DateTime.now().difference(created.toDate()).inSeconds;
      if (age > 60 || VoipCall.active != null) continue; // old, or busy
      _ring(doc.id, doc.data());
      break;
    }
  }

  /// Refuses calls from numbers on the investigator blocklist (unless allowed), else rings.
  Future<void> _ring(String callId, Map<String, dynamic> data) async {
    final number = (data['callerNumber'] ?? '').toString();
    if (await PhoneActions.isBlocked(number)) {
      // the user pressed "Block number" (call report, AI-voice alert or notification)
      debugPrint('[VS] in-app call $callId refused: you blocked this number');
      await VoipCall.refuse(callId);
      return;
    }
    final hit = await ScamList.lookup(number);
    if (hit != null) {
      debugPrint('[VS] in-app call $callId refused: ${hit.blockedReason}');
      await VoipCall.refuse(callId);
      await ScamList.logBlockedCall(number, hit);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(
                'Call from $number blocked: ${hit.blockedReason.substring(9)}')));
      }
      return;
    }
    if (!mounted || VoipCall.active != null) return;
    final call = VoipCall.incoming(callId, data);
    Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => InCallScreen(call: call)));
    // Batch receiver screen open: simulated calls are answered without a tap.
    if (BatchReceiver.armed && data['simulated'] == true) {
      call.autoAccept();
    } else if (data['simulated'] == true) {
      debugPrint(
          '[VS] simulated call rings: "Receive batch calls" is off, answer by hand');
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _blocklistTimer?.cancel();
    _incoming?.cancel();
    super.dispose();
  }

  Future<void> _initializeProtectionAndSync() async {
    // Request required permissions explicitly
    await [
      Permission.phone,
      Permission.notification,
      Permission.contacts,
    ].request();

    // Sync contacts to native cache so that background call screening works seamlessly
    await ContactSyncService.syncContactsToNative();

    // Ask before the first in-app call can arrive.
    if (mounted) await askVoipConsent(context);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      body: _screens[_currentIndex],
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: _currentIndex,
        backgroundColor: AppTheme.surface,
        selectedItemColor: AppTheme.accent,
        unselectedItemColor: Colors.grey,
        type: BottomNavigationBarType.fixed,
        onTap: (index) {
          setState(() {
            _currentIndex = index;
          });
        },
        items: const [
          BottomNavigationBarItem(
            icon: Icon(Icons.shield_outlined),
            label: 'Shield',
          ),
          BottomNavigationBarItem(
            icon: Icon(Icons.call),
            label: 'Call',
          ),
          BottomNavigationBarItem(
            icon: Icon(Icons.history),
            label: 'Logs',
          ),
          BottomNavigationBarItem(
            icon: Icon(Icons.description_outlined),
            label: 'Reports',
          ),
          BottomNavigationBarItem(
            icon: Icon(Icons.settings_outlined),
            label: 'Settings',
          ),
        ],
      ),
    );
  }
}

/// The main Shield tab containing your "Activate Real-Time Detection" button and status card
class ShieldTabScreen extends StatefulWidget {
  const ShieldTabScreen({super.key});

  @override
  State<ShieldTabScreen> createState() => _ShieldTabScreenState();
}

class _ShieldTabScreenState extends State<ShieldTabScreen> {
  bool _isServiceRunning = false;

  @override
  void initState() {
    super.initState();
    _checkServiceStatus();
  }

  Future<void> _checkServiceStatus() async {
    bool running = await FlutterForegroundTask.isRunningService;
    if (mounted) {
      setState(() => _isServiceRunning = running);
    }
  }

  Future<bool> _requestPermissions() async {
    Map<Permission, PermissionStatus> statuses = await [
      Permission.phone,
      Permission.microphone,
      Permission.contacts,
      Permission.notification,
    ].request();

    return (statuses[Permission.phone]?.isGranted ?? false);
  }

  Future<void> _toggleBackgroundService() async {
    if (_isServiceRunning) {
      await FlutterForegroundTask.stopService();
      if (mounted) {
        setState(() => _isServiceRunning = false);
      }
    } else {
      bool granted = await _requestPermissions();
      if (!granted) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text("Permissions are required to run call protection."),
            backgroundColor: AppTheme.danger,
          ),
        );
        return;
      }

      FlutterForegroundTask.init(
        androidNotificationOptions: AndroidNotificationOptions(
          channelId: 'vishing_alerts',
          channelName: 'Vishing Threat Alerts',
          channelDescription: 'Real-time background call protection enabled.',
          channelImportance: NotificationChannelImportance.HIGH,
          priority: NotificationPriority.HIGH,
        ),
        iosNotificationOptions: const IOSNotificationOptions(
          showNotification: true,
          playSound: false,
        ),
        foregroundTaskOptions: ForegroundTaskOptions(
          eventAction: ForegroundTaskEventAction.repeat(5000),
          allowWakeLock: true,
          allowWifiLock: false,
        ),
      );

      await FlutterForegroundTask.startService(
        serviceId: 256,
        notificationTitle: 'Vishing Shield Active',
        notificationIcon: const NotificationIcon(
          metaDataName: 'com.example.vishing_shield.NOTIFICATION_ICON',
          backgroundColor: AppTheme.accent,
        ),
        notificationText: 'Real-time background call protection enabled.',
        callback: startCallback,
      );

      if (mounted) {
        setState(() => _isServiceRunning = true);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Vishing Shield'),
        backgroundColor: AppTheme.surface,
        elevation: 0,
      ),
      body: SafeArea(
        child: Center(
          child: Padding(
            padding: const EdgeInsets.all(24.0),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Container(
                  width: 90,
                  height: 90,
                  decoration: BoxDecoration(
                    color: (_isServiceRunning ? AppTheme.accent : Colors.grey)
                        .withValues(alpha: 0.15),
                    shape: BoxShape.circle,
                    border: Border.all(
                      color: (_isServiceRunning ? AppTheme.accent : Colors.grey)
                          .withValues(alpha: 0.3),
                      width: 2,
                    ),
                  ),
                  child: Icon(
                    _isServiceRunning ? Icons.shield : Icons.shield_outlined,
                    size: 46,
                    color:
                        _isServiceRunning ? AppTheme.accentLight : Colors.grey,
                  ),
                ),
                const SizedBox(height: 24),
                Text(
                  _isServiceRunning
                      ? 'Real-time Detection Active'
                      : 'Real-time Detection Disabled',
                  style: const TextStyle(
                    fontSize: 20,
                    fontWeight: FontWeight.bold,
                    color: AppTheme.textPrimary,
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 8),
                const Text(
                  'Activate real-time protection to start monitoring phone calls for AI voice cloning.',
                  style: TextStyle(
                    fontSize: 13,
                    color: AppTheme.textSecondary,
                  ),
                  textAlign: TextAlign.center,
                ),
                const SizedBox(height: 48),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton(
                    onPressed: _toggleBackgroundService,
                    style: ElevatedButton.styleFrom(
                      backgroundColor:
                          _isServiceRunning ? AppTheme.danger : AppTheme.accent,
                      padding: const EdgeInsets.symmetric(vertical: 16),
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(12),
                      ),
                    ),
                    child: Text(
                      _isServiceRunning
                          ? 'Stop Real-Time Detection'
                          : '▶ Activate Real-Time Detection',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 15,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
