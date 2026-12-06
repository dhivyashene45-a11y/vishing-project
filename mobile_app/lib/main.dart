import 'package:flutter/material.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';

// Auth Screens
import 'screens/auth/login_screen.dart';
import 'screens/auth/register_screen.dart';

// Permissions & Dashboard Screens
import 'screens/auth/permission_request_screen.dart';
import 'screens/home_screen.dart';
import 'screens/forensic_report_screen.dart';
import 'utils/dev_mode.dart';

/// Service provider required by CallHistoryScreen (Logs tab)
class MockApiService {
  // Add backend fetch methods here if needed for call logs
}

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Firebase.initializeApp();
  await DevMode.isOn(); // always false in release builds

  // Initialize foreground task options
  _initForegroundTask();

  runApp(const VishingShieldApp());
}

void _initForegroundTask() {
  FlutterForegroundTask.init(
    androidNotificationOptions: AndroidNotificationOptions(
      channelId: 'vishing_shield_service',
      channelName: 'Vishing Shield Background Service',
      channelDescription:
          'Monitors incoming calls in real-time for vishing threats.',
      channelImportance: NotificationChannelImportance.LOW,
      priority: NotificationPriority.LOW,
    ),
    iosNotificationOptions: const IOSNotificationOptions(
      showNotification: true,
      playSound: false,
    ),
    foregroundTaskOptions: ForegroundTaskOptions(
      eventAction: ForegroundTaskEventAction.nothing(),
      autoRunOnBoot: true,
      autoRunOnMyPackageReplaced: true,
      allowWakeLock: true,
      allowWifiLock: true,
    ),
  );
}

class VishingShieldApp extends StatefulWidget {
  const VishingShieldApp({super.key});

  @override
  State<VishingShieldApp> createState() => _VishingShieldAppState();
}

class _VishingShieldAppState extends State<VishingShieldApp> {
  final GlobalKey<NavigatorState> navigatorKey = GlobalKey<NavigatorState>();
  static const MethodChannel _channel =
      MethodChannel('com.example.vishing_shield/blocked_call');

  @override
  void initState() {
    super.initState();
    _checkInitialIntent();
    _setupMethodCallHandler();
  }

  void _checkInitialIntent() async {
    try {
      final String? blockedNumber =
          await _channel.invokeMethod('getInitialBlockedNumber');
      if (blockedNumber != null && blockedNumber.isNotEmpty) {
        navigatorKey.currentState
            ?.pushNamed('/forensic_report', arguments: blockedNumber);
      }
    } catch (e) {
      // Handle or ignore channel errors during initialization
    }
  }

  void _setupMethodCallHandler() {
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'onCallBlocked') {
        final Map<dynamic, dynamic>? args = call.arguments;
        final number = args?['number'];
        navigatorKey.currentState
            ?.pushNamed('/forensic_report', arguments: number);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return MultiProvider(
      providers: [
        Provider<MockApiService>(create: (_) => MockApiService()),
      ],
      child: MaterialApp(
        navigatorKey: navigatorKey,
        title: 'Vishing Shield',
        debugShowCheckedModeBanner: false,
        theme: ThemeData.dark().copyWith(
          primaryColor: const Color(0xFF1D288A),
          scaffoldBackgroundColor: Colors.black,
        ),
        initialRoute: '/login',
        routes: {
          '/login': (context) => const LoginScreen(),
          '/register': (context) => const RegisterScreen(),
          '/permissions': (context) => const PermissionRequestScreen(),
          '/dashboard': (context) =>
              const WithForegroundTask(child: HomeScreen()),
          '/forensic_report': (context) {
            final args = ModalRoute.of(context)?.settings.arguments as String?;
            return ForensicReportScreen(blockedNumber: args);
          },
        },
      ),
    );
  }
}
