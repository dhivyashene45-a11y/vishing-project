import 'package:flutter/material.dart';
import '../services/phone_service.dart';
import '../theme/app_theme.dart';
import '../utils/dev_mode.dart';
import '../utils/phone_format.dart';

/// Register the phone number other users call you on.
class PhoneNumberScreen extends StatefulWidget {
  const PhoneNumberScreen({super.key});

  @override
  State<PhoneNumberScreen> createState() => _PhoneNumberScreenState();
}

class _PhoneNumberScreenState extends State<PhoneNumberScreen> {
  final _number = TextEditingController();
  final _code = TextEditingController();
  Map<String, dynamic>? _mine;
  String? _verificationId;
  bool _busy = false;
  bool _dev = false;
  String _message = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final dev = await DevMode.isOn();
    try {
      final mine = await PhoneService.mine();
      if (mounted) setState(() => _mine = mine);
    } catch (e) {
      _show(e);
    }
    if (mounted) setState(() => _dev = dev);
  }

  void _show(Object e) {
    if (mounted) {
      setState(() => _message = e.toString().replaceFirst('Exception: ', ''));
    }
  }

  Future<void> _run(Future<void> Function() work) async {
    setState(() {
      _busy = true;
      _message = '';
    });
    try {
      await work();
    } catch (e) {
      _show(e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String? get _e164 => normalizePhone(_number.text);

  Future<void> _sendCode() => _run(() async {
        final number = _e164;
        if (number == null) throw Exception('Enter a valid number, e.g. 012-345 6789.');
        final id = await PhoneService.sendCode(number);
        if (id == null) {
          await _load(); // verified automatically
          _message = 'Number verified.';
        } else {
          setState(() => _verificationId = id);
          _message = 'Enter the 6-digit code sent to $number.';
        }
      });

  Future<void> _confirm() => _run(() async {
        await PhoneService.confirmCode(_verificationId!, _code.text);
        _verificationId = null;
        _code.clear();
        await _load();
        _message = 'Number verified.';
      });

  Future<void> _saveUnverified() => _run(() async {
        final number = _e164;
        if (number == null) throw Exception('Enter a valid number, e.g. 012-345 6789.');
        await PhoneService.saveUnverified(number);
        await _load();
        _message = 'Saved as "Number not verified".';
      });

  @override
  void dispose() {
    _number.dispose();
    _code.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    const white = TextStyle(color: Colors.white);
    final mine = _mine;
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
          title: const Text('My phone number'),
          backgroundColor: AppTheme.surface),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        if (mine?['number'] != null)
          ListTile(
            leading: Icon(
                mine!['verified'] == true ? Icons.verified : Icons.help_outline,
                color: mine['verified'] == true
                    ? AppTheme.success
                    : AppTheme.warning),
            title: Text(mine['number'] as String, style: white),
            subtitle: Text(
                mine['verified'] == true
                    ? 'Verified number'
                    : 'Number not verified',
                style: AppTheme.bodySmall),
          )
        else
          const Text('No number yet. Other users call you on this number.',
              style: white),
        const SizedBox(height: 16),
        TextField(
          controller: _number,
          keyboardType: TextInputType.phone,
          style: white,
          decoration: const InputDecoration(
              labelText: 'Phone number, e.g. 012-345 6789',
              border: OutlineInputBorder()),
        ),
        const SizedBox(height: 12),
        FilledButton(
            onPressed: _busy ? null : _sendCode,
            child: const Text('Verify by SMS')),
        if (_verificationId != null) ...[
          const SizedBox(height: 12),
          TextField(
            controller: _code,
            keyboardType: TextInputType.number,
            style: white,
            decoration: const InputDecoration(
                labelText: 'Code from the SMS', border: OutlineInputBorder()),
          ),
          const SizedBox(height: 8),
          FilledButton(
              onPressed: _busy ? null : _confirm,
              child: const Text('Confirm code')),
        ],
        if (_dev) ...[
          const Divider(height: 32),
          const Text('Developer mode', style: TextStyle(color: AppTheme.warning)),
          OutlinedButton(
              onPressed: _busy ? null : _saveUnverified,
              child: const Text('Save without SMS check (not verified)')),
        ],
        const SizedBox(height: 12),
        Text(_message, style: const TextStyle(color: AppTheme.warning)),
      ]),
    );
  }
}
