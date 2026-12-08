import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:permission_handler/permission_handler.dart';
import '../../models/notification_options.dart';
import '../../services/grant_service.dart';
import '../../theme/app_theme.dart';
import '../home_screen.dart'; // Adjust import path to match your HomeScreen file location

class PermissionRequestScreen extends StatefulWidget {
  const PermissionRequestScreen({super.key});

  @override
  State<PermissionRequestScreen> createState() =>
      _PermissionRequestScreenState();
}

class _PermissionRequestScreenState extends State<PermissionRequestScreen> {
  bool _isRequesting = false;

  // Individual permission toggles
  bool _allowPhone = true;
  bool _allowMic = true;
  bool _allowNotification = true;

  // Explicit Investigator Dashboard Access Toggle
  bool _allowInvestigatorAccess = false;
  bool _savedSharing = false;

  @override
  void initState() {
    super.initState();
    AppForegroundConfig.initTask();
    _loadSharingChoice();
  }

  Future<void> _submitPermissionsAndProceed() async {
    setState(() => _isRequesting = true);

    try {
      // 1. Request checked Android System permissions
      if (_allowPhone) {
        await Permission.phone.request();
        // Android 10+: become the call-screening app, so SIM calls get a pre-call risk alert
        // while they ring. Android shows its own "Set as default caller ID & spam app" dialog.
        try {
          await const MethodChannel('com.example.vishing_shield/role')
              .invokeMethod('requestRole');
        } catch (_) {}
      }
      if (_allowMic) {
        await Permission.microphone.request();
      }
      if (_allowNotification) {
        await Permission.notification.request();
      }

      // Request Battery Optimization Exclusion if enabled on Android
      if (Platform.isAndroid && (_allowPhone || _allowMic)) {
        if (!await FlutterForegroundTask.isIgnoringBatteryOptimizations) {
          await FlutterForegroundTask.requestIgnoreBatteryOptimization();
        }
      }

      // 2. Save the sharing choice if the user changed it
      if (_allowInvestigatorAccess != _savedSharing) {
        await GrantService.setSharing(_allowInvestigatorAccess);
      }

      if (!mounted) return;

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text("Permissions saved successfully!"),
          backgroundColor: AppTheme.accent,
        ),
      );

      // Navigate to Home Screen
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (context) => const HomeScreen()),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text("Error submitting permissions: $e"),
            backgroundColor: AppTheme.danger,
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() => _isRequesting = false);
      }
    }
  }

  /// Shows the choice the user saved earlier. Off until they turn it on.
  Future<void> _loadSharingChoice() async {
    try {
      final sharing = await GrantService.isSharing();
      if (mounted) {
        setState(() {
          _allowInvestigatorAccess = sharing;
          _savedSharing = sharing;
        });
      }
    } catch (_) {
      // Keep it off; nothing is written unless the user changes it.
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24.0),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const SizedBox(height: 12),
              const Icon(
                Icons.security_outlined,
                size: 64,
                color: AppTheme.accent,
              ),
              const SizedBox(height: 16),
              const Text(
                "Access & Permissions",
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: AppTheme.textPrimary,
                  fontSize: 22,
                  fontWeight: FontWeight.bold,
                ),
              ),
              const SizedBox(height: 8),
              const Text(
                "Select which features you would like to enable. You can disable investigator access and proceed.",
                textAlign: TextAlign.center,
                style: TextStyle(color: AppTheme.textLight, fontSize: 13),
              ),
              const SizedBox(height: 24),

              // Checkbox Item 1: Phone State
              _buildCheckboxTile(
                title: "Phone State & Call Log",
                subtitle:
                    "Used on-device to inspect incoming calls and display pre-call risk warnings.",
                value: _allowPhone,
                onChanged: (val) => setState(() => _allowPhone = val ?? false),
                icon: Icons.phone_in_talk,
              ),
              const SizedBox(height: 12),

              // Checkbox Item 2: Microphone
              _buildCheckboxTile(
                title: "Microphone Access",
                subtitle:
                    "Used during active calls. Short audio clips are sent to the analysis server to check for AI voices.",
                value: _allowMic,
                onChanged: (val) => setState(() => _allowMic = val ?? false),
                icon: Icons.mic,
              ),
              const SizedBox(height: 12),

              // Checkbox Item 3: Notifications
              _buildCheckboxTile(
                title: "Notifications & Alert Overlays",
                subtitle:
                    "Used to display real-time threat level warnings during suspected vishing calls.",
                value: _allowNotification,
                onChanged: (val) =>
                    setState(() => _allowNotification = val ?? false),
                icon: Icons.notifications_active,
              ),
              const SizedBox(height: 12),

              const Divider(color: Colors.white12, height: 28),

              // Checkbox Item 4: Web Dashboard Investigator Access
              _buildCheckboxTile(
                title: "Share My Call Logs with the Investigator",
                subtitle:
                    "Optional. The investigator can see your call logs and results. You can stop sharing at any time in Settings.",
                value: _allowInvestigatorAccess,
                onChanged: (val) =>
                    setState(() => _allowInvestigatorAccess = val ?? false),
                icon: Icons.policy_outlined,
                highlight: true,
              ),

              const SizedBox(height: 32),

              ElevatedButton(
                onPressed: _isRequesting ? null : _submitPermissionsAndProceed,
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppTheme.accent,
                  padding: const EdgeInsets.symmetric(vertical: 16),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
                child: _isRequesting
                    ? const SizedBox(
                        height: 20,
                        width: 20,
                        child: CircularProgressIndicator(
                          color: Colors.white,
                          strokeWidth: 2,
                        ),
                      )
                    : Text(
                        _allowInvestigatorAccess
                            ? "Share & Continue"
                            : "Continue Without Sharing",
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 15,
                          fontWeight: FontWeight.bold,
                        ),
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildCheckboxTile({
    required String title,
    required String subtitle,
    required bool value,
    required ValueChanged<bool?> onChanged,
    required IconData icon,
    bool highlight = false,
  }) {
    // Material (not a coloured Container): the tile paints its ink on the nearest Material.
    return Material(
      color: highlight
          ? AppTheme.accent.withValues(alpha: 0.1)
          : AppTheme.surface,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(
          color: highlight
              ? AppTheme.accent.withValues(alpha: 0.4)
              : Colors.white10,
        ),
      ),
      child: CheckboxListTile(
        value: value,
        onChanged: onChanged,
        activeColor: AppTheme.accent,
        checkColor: Colors.white,
        secondary:
            Icon(icon, color: highlight ? AppTheme.accent : AppTheme.textLight),
        title: Text(
          title,
          style: const TextStyle(
            color: AppTheme.textPrimary,
            fontWeight: FontWeight.bold,
            fontSize: 14,
          ),
        ),
        subtitle: Text(
          subtitle,
          style: const TextStyle(color: AppTheme.textLight, fontSize: 12),
        ),
        contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      ),
    );
  }
}
