import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_call.dart';
import '../../services/voip/voip_samples.dart';
import '../../theme/app_theme.dart';
import '../../utils/dev_mode.dart';
import '../../utils/phone_format.dart';
import 'number_field.dart';
import 'batch_screen.dart';
import 'eval_screen.dart';
import 'in_call_screen.dart';
import 'voip_consent.dart';

/// Call another user by email.
class VoipHomeScreen extends StatefulWidget {
  const VoipHomeScreen({super.key});

  @override
  State<VoipHomeScreen> createState() => _VoipHomeScreenState();
}

class _VoipHomeScreenState extends State<VoipHomeScreen> {
  static const _recentKey = 'voip_recent_numbers';
  final _number = TextEditingController();
  bool _dev = false;
  List<String> _recent = [];
  List<VoipSample> _samples = [];
  VoipSample? _sample;
  bool _testMode = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    final dev = await DevMode.isOn();
    final samples = dev ? await VoipSamples.list() : <VoipSample>[];
    if (!mounted) return;
    setState(() {
      _dev = dev;
      _recent = prefs.getStringList(_recentKey) ?? [];
      _samples = samples;
      _sample = samples.isEmpty ? null : samples.first;
    });
  }

  Future<void> _call(String raw) async {
    if (_busy || VoipCall.active != null) return;
    final number = normalizePhone(raw);
    if (number == null) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(
          content: Text('Enter a valid number, e.g. 012-345 6789.')));
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() => _busy = true);
    try {
      await askVoipConsent(context);
      final user = await VoipApi.lookup(number);
      final call = await VoipCall.start(user,
          sampleName: _testMode ? _sample?.path : null);
      final recent =
          [call.peerNumber, ..._recent.where((e) => e != call.peerNumber)]
              .take(10)
              .toList();
      final prefs = await SharedPreferences.getInstance();
      await prefs.setStringList(_recentKey, recent);
      if (!mounted) {
        await call.hangUp();
        return;
      }
      setState(() => _recent = recent);
      await Navigator.of(context).push(
          MaterialPageRoute(builder: (_) => InCallScreen(call: call)));
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(e.toString().replaceFirst('Exception: ', ''))));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _number.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
          title: const Text('In-app call'), backgroundColor: AppTheme.surface),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        NumberField(controller: _number, label: 'Number to call'),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: _busy ? null : () => _call(_number.text),
          icon: const Icon(Icons.call),
          label: Text(_busy ? 'Please wait...' : 'Call'),
        ),
        const SizedBox(height: 16),
        for (final number in _recent)
          ListTile(
            leading: const Icon(Icons.history, color: Colors.white54),
            title: Text(number, style: const TextStyle(color: Colors.white)),
            trailing: const Icon(Icons.call, color: AppTheme.success),
            onTap: _busy ? null : () => _call(number),
          ),
        if (_dev) ...[
          const Divider(),
          ListTile(
            leading: const Icon(Icons.checklist, color: Colors.white54),
            title: const Text('Recording checklist',
                style: TextStyle(color: Colors.white)),
            onTap: () => Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const EvalScreen())),
          ),
          ListTile(
            leading: const Icon(Icons.queue_music, color: Colors.white54),
            title: const Text('Simulated caller - batch',
                style: TextStyle(color: Colors.white)),
            subtitle: const Text(
                'Many labelled clips through Agora (phone A sends, phone B receives)',
                style: AppTheme.bodySmall),
            onTap: () => Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const BatchScreen())),
          ),
          SwitchListTile(
            title: const Text('Simulated AI caller',
                style: TextStyle(color: Colors.white)),
            subtitle: Text(
                _samples.isEmpty
                    ? 'No test files found'
                    : 'Plays a file into the call. Your microphone is off.',
                style: AppTheme.bodySmall),
            value: _testMode,
            onChanged: _samples.isEmpty
                ? null
                : (v) => setState(() => _testMode = v),
          ),
          if (_testMode)
            DropdownButton<VoipSample>(
              isExpanded: true,
              value: _sample,
              items: [
                for (final s in _samples)
                  DropdownMenuItem(
                      value: s,
                      child: Text(s.title, overflow: TextOverflow.ellipsis)),
              ],
              onChanged: (v) => setState(() => _sample = v),
            ),
        ],
      ]),
    );
  }
}
