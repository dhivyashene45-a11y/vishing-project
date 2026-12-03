import 'package:flutter/material.dart';
import '../theme/app_theme.dart';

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
            title: 'General',
            children: [
              _buildTile(
                icon: Icons.shield_outlined,
                title: 'Privacy & Data Handling',
                subtitle: 'Your audio is processed securely on-device',
                onTap: () {
                  _showInfoDialog(
                    context,
                    'Privacy & Data Handling',
                    'All call audio streams and voice forensic evaluations are processed locally on your device hardware to ensure total user data privacy and compliance.',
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
