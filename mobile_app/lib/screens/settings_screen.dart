import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../config/app_config.dart';
import '../services/grant_service.dart';
import '../services/scam_list.dart';
import '../utils/myt_time.dart';
import '../utils/dev_mode.dart';
import 'phone_number_screen.dart';
import 'tutorial_screen.dart';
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
          ValueListenableBuilder<bool>(
            valueListenable: DevMode.on,
            builder: (_, on, __) => on
                ? Padding(
                    padding: const EdgeInsets.only(bottom: 16),
                    child: _buildSection(
                        title: 'Developer',
                        children: const [_DeveloperSwitch()]),
                  )
                : const SizedBox.shrink(),
          ),
          _buildSection(
            title: 'SIM calls',
            children: const [_PreCallSettings()],
          ),
          const SizedBox(height: 16),
          _buildSection(
            title: 'General',
            children: [
              _buildTile(
                icon: Icons.school_outlined,
                title: 'How Vishing Shield works',
                subtitle:
                    'The 3-screen guide: alerts, protected calls, what to do',
                onTap: () => Navigator.of(context).push(
                    MaterialPageRoute(builder: (_) => const TutorialScreen())),
              ),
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
              const _VersionTile(),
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
    // Material (not a coloured Container): ListTiles paint their ink on the nearest Material.
    return Material(
      color: AppTheme.surface,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: AppTheme.border),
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

/// Turns sharing with the investigator on or off, and says what the investigator decided.
class _SharingSwitch extends StatefulWidget {
  const _SharingSwitch();

  @override
  State<_SharingSwitch> createState() => _SharingSwitchState();
}

class _SharingSwitchState extends State<_SharingSwitch> {
  SharingStatus? _status;
  bool _busy = true;
  String _error = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final s = await GrantService.status();
      if (mounted) {
        setState(() {
          _status = s;
          _error = '';
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error =
            'Sharing status could not be loaded. Check the connection.');
      }
    }
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _change(bool value) async {
    setState(() => _busy = true);
    try {
      final s = await GrantService.setSharing(value);
      if (mounted) {
        setState(() {
          _status = s;
          _error = '';
        });
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(e.toString().replaceFirst('Exception: ', ''))));
      }
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final s = _status;
    final color = s == null || !s.granted
        ? AppTheme.textSecondary
        : s.decision == 'accepted'
            ? AppTheme.success
            : AppTheme.warning;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      SwitchListTile(
        title: const Text('Share my call logs with the investigator',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: const Text(
            'Call logs and detection results only, never audio. Turn it off to stop at once.',
            style: AppTheme.bodySmall),
        value: s?.granted ?? false,
        onChanged: _busy || s == null ? null : _change,
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        child: Row(children: [
          Icon(s?.granted == true ? Icons.visibility : Icons.visibility_off,
              size: 16, color: color),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
                _busy
                    ? 'Checking...'
                    : _error.isNotEmpty
                        ? _error
                        : 'Status: ${s!.text}',
                style: TextStyle(
                    color: _error.isNotEmpty ? AppTheme.warning : color,
                    fontSize: 13)),
          ),
          if (!_busy)
            IconButton(
                onPressed: _load,
                tooltip: 'Refresh',
                icon: const Icon(Icons.refresh,
                    size: 18, color: AppTheme.textSecondary)),
        ]),
      ),
    ]);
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
      subtitle:
          const Text('Used from the next call', style: AppTheme.bodySmall),
      value: _on,
      onChanged: (v) async {
        await VoipSettings.setDetectionEnabled(v);
        if (mounted) setState(() => _on = v);
      },
    );
  }
}

/// Module 1 for SIM calls: call-screening role, "Silence high-risk calls", blocked/reported numbers.
class _PreCallSettings extends StatefulWidget {
  const _PreCallSettings();

  /// Read by VishingCallScreeningService (FlutterSharedPreferences, "flutter." prefix).
  static const silenceKey = 'silence_high_risk';
  static const autoRejectKey = 'auto_reject_high_risk';

  @override
  State<_PreCallSettings> createState() => _PreCallSettingsState();
}

class _PreCallSettingsState extends State<_PreCallSettings>
    with WidgetsBindingObserver {
  static const _native = MethodChannel('com.example.vishing_shield/role');
  bool _silence = false;
  bool _autoReject = false;
  bool? _roleHeld;
  int _blocked = 0, _reported = 0;
  DateTime? _synced;
  int _flagged = 0;
  bool _syncing = false;
  String? _syncError;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _load(); // back from Android's role dialog
    }
  }

  Future<void> _load() async {
    final p = await SharedPreferences.getInstance();
    bool? held;
    var blocked = 0, reported = 0;
    try {
      held = await _native.invokeMethod<bool>('isScreeningRoleHeld');
      final lists = await _native.invokeMethod<Map>('listedNumbers');
      blocked = (lists?['blocked'] as List?)?.length ?? 0;
      reported = (lists?['reported'] as List?)?.length ?? 0;
    } catch (_) {}
    final synced = await ScamList.lastSynced();
    final flagged = await ScamList.count();
    if (!mounted) return;
    setState(() {
      _synced = synced;
      _flagged = flagged;
      _silence = p.getBool(_PreCallSettings.silenceKey) ?? false;
      _autoReject = p.getBool(_PreCallSettings.autoRejectKey) ?? false;
      _roleHeld = held;
      _blocked = blocked;
      _reported = reported;
    });
  }

  Future<void> _syncNow() async {
    setState(() {
      _syncing = true;
      _syncError = null;
    });
    final ok = await ScamList.syncIfDue(force: true, why: 'Sync now');
    await _load();
    if (mounted) {
      setState(() {
        _syncing = false;
        _syncError = ok
            ? null
            : 'Not synced: check the internet and that you are signed in.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      ListTile(
        title: const Text('Investigator blocklist',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: Text(
            '$_flagged numbers on this phone. Last synced: '
            '${_synced == null ? 'never' : formatMyt(_synced!)}'
            '${_syncError == null ? '' : '\n$_syncError'}',
            style: AppTheme.bodySmall),
        trailing: _syncing
            ? const SizedBox(
                width: 20,
                height: 20,
                child: CircularProgressIndicator(strokeWidth: 2))
            : TextButton(onPressed: _syncNow, child: const Text('Sync now')),
      ),
      ListTile(
        title: const Text('Caller risk alert while ringing',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: Text(
            _roleHeld == true
                ? 'On: unknown and hidden numbers are checked before you answer'
                : 'Off: set this app as the caller ID & spam app (Android 10+)',
            style: AppTheme.bodySmall),
        trailing: _roleHeld == true
            ? const Icon(Icons.check_circle, color: AppTheme.success)
            : TextButton(
                onPressed: () async {
                  try {
                    await _native.invokeMethod('requestRole');
                  } catch (_) {}
                },
                child: const Text('Turn on')),
      ),
      SwitchListTile(
        title: const Text('Silence high-risk calls',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: const Text(
            'The phone does not ring for HIGH risk; the call is not rejected and is logged. '
            'Only numbers you blocked are rejected.',
            style: AppTheme.bodySmall),
        value: _silence,
        onChanged: (v) async {
          final p = await SharedPreferences.getInstance();
          await p.setBool(_PreCallSettings.silenceKey, v);
          if (mounted) setState(() => _silence = v);
        },
      ),
      SwitchListTile(
        title: const Text('Auto-reject high-risk calls',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: const Text(
            'HIGH risk calls (score 60 or more) are rejected before they ring. '
            'You see them in Call History with the reason. Numbers you allowed still ring.',
            style: AppTheme.bodySmall),
        value: _autoReject,
        onChanged: (v) async {
          final p = await SharedPreferences.getInstance();
          await p.setBool(_PreCallSettings.autoRejectKey, v);
          if (mounted) setState(() => _autoReject = v);
        },
      ),
      ListTile(
        title: const Text('Blocked and reported numbers',
            style: TextStyle(color: AppTheme.textPrimary)),
        subtitle: Text(
            '$_blocked blocked, $_reported reported (on this phone). '
            'Use the buttons on the caller risk alert to add numbers.',
            style: AppTheme.bodySmall),
        trailing: _blocked + _reported == 0
            ? null
            : TextButton(
                onPressed: () async {
                  await _native.invokeMethod('clearListedNumbers');
                  await _load();
                },
                child: const Text('Clear')),
      ),
    ]);
  }
}

/// Developer mode on/off (shown only after it was unlocked; never in release builds).
class _DeveloperSwitch extends StatelessWidget {
  const _DeveloperSwitch();

  @override
  Widget build(BuildContext context) {
    return SwitchListTile(
      title: const Text('Developer mode',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text(
          'Recording checklist, simulated callers and raw scores. Not in release builds.',
          style: AppTheme.bodySmall),
      value: true,
      onChanged: (v) => DevMode.set(v),
    );
  }
}

/// App version. In debug builds, 7 taps unlock developer mode.
class _VersionTile extends StatefulWidget {
  const _VersionTile();

  @override
  State<_VersionTile> createState() => _VersionTileState();
}

class _VersionTileState extends State<_VersionTile> {
  int _taps = 0;

  @override
  void initState() {
    super.initState();
    DevMode.isOn();
  }

  void _tap() {
    if (!DevMode.available || DevMode.on.value) return;
    _taps++;
    final left = DevMode.tapsToUnlock - _taps;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    if (left <= 0) {
      DevMode.set(true);
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('Developer mode is on.')));
    } else if (_taps >= 3) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          duration: const Duration(milliseconds: 700),
          content: Text('$left more taps for developer mode')));
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListTile(
      leading: const Icon(Icons.info_outline, color: AppTheme.textSecondary),
      title: const Text('App version',
          style: TextStyle(color: AppTheme.textPrimary)),
      subtitle: const Text(AppConfig.appVersion, style: AppTheme.bodySmall),
      onTap: _tap,
    );
  }
}
