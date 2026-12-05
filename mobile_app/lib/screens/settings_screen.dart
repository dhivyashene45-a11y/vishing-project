import 'package:flutter/material.dart';
import '../services/grant_service.dart';
import '../utils/dev_mode.dart';
import 'phone_number_screen.dart';
import 'package:flutter/foundation.dart';
import '../services/call_stream_processor.dart';
import '../services/voip/voip_settings.dart';
import '../theme/app_theme.dart';
import 'package:shared_preferences/shared_preferences.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Settings'),
        backgroundColor: AppTheme.surface,
        elevation: 0,
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _buildSection(
            title: 'Call Shield Protection',
            children: [
              _buildSwitchTile(
                title: 'Real-time Scam Detection',
                subtitle: 'Analyze incoming calls automatically',
                value: true,
                onChanged: (v) {},
              ),
              _buildSwitchTile(
                title: 'Scam Alerts',
                subtitle: 'Pop-up notification for detected scam voices',
                value: true,
                onChanged: (v) {},
              ),
            ],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'Sharing',
            children: const [_SharingSwitch()],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'In-app calls',
            children: [
              _buildTile(
                icon: Icons.phone_android,
                title: 'My phone number',
                subtitle: 'Others call you on this number',
                onTap: () => Navigator.of(context).push(MaterialPageRoute(
                    builder: (_) => const PhoneNumberScreen())),
              ),
              const _VoiceCheckSwitch(),
            ],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'Developer',
            children: const [_DeveloperSwitch()],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'SIM calls',
            children: const [_OutgoingSwitch()],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'General',
            children: [
              _buildTile(
                icon: Icons.shield_outlined,
                title: 'Privacy & Data Handling',
                subtitle: 'How your call audio and logs are used',
                onTap: () {
                  _showInfoDialog(
                    context,
                    'Privacy & Data Handling',
                    'During a call, short audio clips are sent to the Vishing Shield server to check for an AI voice. The server deletes each clip after checking it. The result is saved in your call log. An investigator can see your logs only if you turn on sharing.',
                  );
                },
              ),
              _buildTile(
                icon: Icons.help_outline,
                title: 'Help & Support',
                subtitle: 'Learn how voice scam detection works',
                onTap: () {
                  _showInfoDialog(
                    context,
                    'Help & Support',
                    'Vishing Shield runs real-time stream listeners in the background during active telephone calls, evaluating audio patterns against synthetic voice cloning signatures and known scam profiles.',
                  );
                },
              ),
            ],
          ),
        ],
      ),
    );
  }

  void _showInfoDialog(BuildContext context, String title, String message) {
    showDialog(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: AppTheme.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: Text(title, style: const TextStyle(color: AppTheme.textPrimary)),
        content: Text(
          message,
          style: const TextStyle(color: AppTheme.textSecondary, height: 1.4),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child:
                const Text('Close', style: TextStyle(color: AppTheme.accent)),
          ),
        ],
      ),
    );
  }

  Widget _buildSection({
    required String title,
    required List<Widget> children,
  }) {
    return Container(
      decoration: BoxDecoration(
        color: AppTheme.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppTheme.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: Text(
              title,
              style: const TextStyle(
                fontSize: 14,
                fontWeight: FontWeight.bold,
                color: AppTheme.textSecondary,
              ),
            ),
          ),
          ...children,
        ],
      ),
    );
  }

  Widget _buildSwitchTile({
    required String title,
    required String subtitle,
    required bool value,
    required Function(bool) onChanged,
  }) {
    return SwitchListTile(
      title: Text(title, style: const TextStyle(color: AppTheme.textPrimary)),
      subtitle: Text(subtitle, style: AppTheme.bodySmall),
      value: value,
      onChanged: onChanged,
    );
  }

  Widget _buildTile({
    required IconData icon,
    required String title,
    required String subtitle,
    required VoidCallback onTap,
  }) {
    return ListTile(
      leading: Icon(icon, color: AppTheme.textSecondary),
      title: Text(title, style: const TextStyle(color: AppTheme.textPrimary)),
      subtitle: Text(subtitle, style: AppTheme.bodySmall),
      trailing: const Icon(Icons.chevron_right, color: AppTheme.textMuted),
      onTap: onTap,
    );
  }
}

/// Turns sharing with the investigator on or off.
class _SharingSwitch extends StatefulWidget {
  const _SharingSwitch();

  @override
  State<_SharingSwitch> createState() => _SharingSwitchState();
}

class _SharingSwitchState extends State<_SharingSwitch> {
  bool? _sharing; // null while loading or saving

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    bool sharing = false;
    try {
      sharing = await GrantService.isSharing();
    } catch (_) {}
    if (mounted) setState(() => _sharing = sharing);
  }

  Future<void> _change(bool value) async {
    final before = _sharing;
    setState(() => _sharing = null);
    try {
      await GrantService.setSharing(value);
      if (mounted) setState(() => _sharing = value);
    } catch (_) {
      if (!mounted) return;
      setState(() => _sharing = before);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not save. Please try again.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      title: const Text('Share call logs with the investigator',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text('Turn this off to stop sharing at once',
          style: AppTheme.bodySmall),
      value: _sharing ?? false,
      onChanged: _sharing == null ? null : _change,
    );
  }
}

/// Turns the AI-voice check for in-app calls on or off.
class _VoiceCheckSwitch extends StatefulWidget {
  const _VoiceCheckSwitch();

  @override
  State<_VoiceCheckSwitch> createState() => _VoiceCheckSwitchState();
}

class _VoiceCheckSwitchState extends State<_VoiceCheckSwitch> {
  bool _on = false;

  @override
  void initState() {
    super.initState();
    VoipSettings.detectionEnabled().then((v) {
      if (mounted) setState(() => _on = v ?? false);
    });
  }

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      title: const Text('Check in-app calls for AI voices',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text('Used from the next call',
          style: AppTheme.bodySmall),
      value: _on,
      onChanged: (v) async {
        await VoipSettings.setDetectionEnabled(v);
        if (mounted) setState(() => _on = v);
      },
    );
  }
}

class _OutgoingSwitch extends StatefulWidget {
  const _OutgoingSwitch();

  @override
  State<_OutgoingSwitch> createState() => _OutgoingSwitchState();
}

class _OutgoingSwitchState extends State<_OutgoingSwitch> {
  bool _on = false;

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) {
      if (mounted) {
        setState(
            () => _on = p.getBool(CallStreamProcessor.outgoingKey) ?? false);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      title: const Text('Also analyse outgoing calls',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text('Off: only incoming SIM calls are analysed',
          style: AppTheme.bodySmall),
      value: _on,
      onChanged: (v) async {
        final p = await SharedPreferences.getInstance();
        await p.setBool(CallStreamProcessor.outgoingKey, v);
        if (mounted) setState(() => _on = v);
      },
    );
  }
}

/// Shows the Recording checklist and Simulated AI caller in release builds.
class _DeveloperSwitch extends StatefulWidget {
  const _DeveloperSwitch();

  @override
  State<_DeveloperSwitch> createState() => _DeveloperSwitchState();
}

class _DeveloperSwitchState extends State<_DeveloperSwitch> {
  bool _on = false;

  @override
  void initState() {
    super.initState();
    SharedPreferences.getInstance().then((p) {
      if (mounted) setState(() => _on = p.getBool(DevMode.key) ?? false);
    });
  }

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      title: const Text('Developer mode',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text(
          kDebugMode
              ? 'Always on in this debug build'
              : 'Shows the Recording checklist and test tools',
          style: AppTheme.bodySmall),
      value: kDebugMode || _on,
      onChanged: kDebugMode
          ? null
          : (v) async {
              final p = await SharedPreferences.getInstance();
              await p.setBool(DevMode.key, v);
              if (mounted) setState(() => _on = v);
            },
    );
  }
}
