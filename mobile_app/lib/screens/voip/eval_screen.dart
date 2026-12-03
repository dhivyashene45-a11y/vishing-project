import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_call.dart';
import '../../services/voip/voip_samples.dart';
import '../../services/voip/voip_settings.dart';
import '../../theme/app_theme.dart';
import 'in_call_screen.dart';

/// Makes labelled test calls. The server saves the audio and the label.
class EvalScreen extends StatefulWidget {
  const EvalScreen({super.key});

  @override
  State<EvalScreen> createState() => _EvalScreenState();
}

class _EvalScreenState extends State<EvalScreen> {
  final _email = TextEditingController();
  final _source = TextEditingController();
  bool _ai = false;
  String _group = 'dev';
  bool _consent = false;
  bool _busy = false;
  List<String> _files = [];
  String? _file;
  Map<String, dynamic>? _progress;
  String _message = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    // Own files only: files inside the app are dataset clips.
    final files = (await VoipSamples.list())
        .where((f) => !f.startsWith('assets/'))
        .toList();
    if (!mounted) return;
    setState(() {
      _email.text = prefs.getString('eval_email') ?? '';
      _files = files;
      _file = files.isEmpty ? null : files.first;
    });
    await _refresh();
  }

  Future<void> _refresh() async {
    try {
      final p = await VoipApi.evalProgress();
      if (mounted) setState(() => _progress = p);
    } catch (e) {
      if (mounted) setState(() => _message = _clean(e));
    }
  }

  String _clean(Object e) => e.toString().replaceFirst('Exception: ', '');

  String? get _missing {
    if (_email.text.trim().isEmpty) return 'Enter the email of phone B.';
    if (_source.text.trim().isEmpty) {
      return _ai ? 'Enter the AI tool name.' : 'Enter the speaker ID.';
    }
    if (_ai && _file == null) return 'Copy your AI files to the phone first.';
    if (!_consent) return 'Tick the permission box.';
    return null;
  }

  Future<void> _call() async {
    if (_busy || VoipCall.active != null) return;
    final missing = _missing;
    if (missing != null) {
      setState(() => _message = missing);
      return;
    }
    setState(() {
      _busy = true;
      _message = '';
    });
    try {
      await VoipSettings.setDetectionEnabled(true);
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('eval_email', _email.text.trim());
      final user = await VoipApi.lookup(_email.text.trim());
      final sample = _ai ? _file : null;
      final call = await VoipCall.start(
        user['uid'] as String,
        user['email'] as String,
        sampleName: sample,
        beforeRinging: (id) => VoipApi.evalLabel({
          'callId': id,
          'label': _ai ? 'ai' : 'real',
          'sourceId': _source.text.trim(),
          'fileName': sample?.split('/').last ?? '',
          'group': _group,
          'consent': _consent,
        }),
      );
      if (!mounted) {
        await call.hangUp();
        return;
      }
      await Navigator.of(context)
          .push(MaterialPageRoute(builder: (_) => InCallScreen(call: call)));
      // The other phone saves the result when the call ends.
      await Future.delayed(const Duration(seconds: 3));
      if (!_ai) _consent = false; // ask again for the next person
      await _refresh();
    } catch (e) {
      if (mounted) setState(() => _message = _clean(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _email.dispose();
    _source.dispose();
    super.dispose();
  }

  Widget _checklist() {
    final p = _progress;
    if (p == null) return const SizedBox.shrink();
    final counts = p['counts'] as Map;
    final last = p['last'] as Map?;
    Widget line(String key, String name) {
      final n = counts[key] as int;
      final done = n >= (p['target'] as int);
      return ListTile(
        dense: true,
        leading: Icon(done ? Icons.check_circle : Icons.circle_outlined,
            color: done ? AppTheme.success : Colors.grey),
        title: Text('$name: $n of ${p['target']}',
            style: const TextStyle(color: Colors.white)),
      );
    }

    return Column(children: [
      line('dev_real', 'Dev, real'),
      line('dev_ai', 'Dev, AI'),
      line('test_real', 'Test, real'),
      line('test_ai', 'Test, AI'),
      if (last != null)
        Text(
            'Last call: ${last['group']}, ${last['label']}, '
            '${last['source_id']}, ${last['audio_seconds']} s - '
            '${last['valid'] == 'yes' ? 'saved' : 'NOT COUNTED: ${last['problem']}'}',
            style: TextStyle(
                color: last['valid'] == 'yes'
                    ? AppTheme.success
                    : AppTheme.warning)),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    InputDecoration box(String label) => InputDecoration(
        labelText: label, border: const OutlineInputBorder());
    const white = TextStyle(color: Colors.white);
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Recording checklist'),
        backgroundColor: AppTheme.surface,
        actions: [
          IconButton(onPressed: _refresh, icon: const Icon(Icons.refresh)),
        ],
      ),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        _checklist(),
        const SizedBox(height: 16),
        TextField(
            controller: _email,
            style: white,
            decoration: box('Email of phone B')),
        const SizedBox(height: 12),
        SegmentedButton<bool>(
          segments: const [
            ButtonSegment(value: false, label: Text('Real voice')),
            ButtonSegment(value: true, label: Text('AI voice')),
          ],
          selected: {_ai},
          onSelectionChanged: (v) => setState(() {
            _ai = v.first;
            _source.clear();
            _consent = false;
          }),
        ),
        const SizedBox(height: 12),
        SegmentedButton<String>(
          segments: const [
            ButtonSegment(value: 'dev', label: Text('Dev')),
            ButtonSegment(value: 'test', label: Text('Test')),
          ],
          selected: {_group},
          onSelectionChanged: (v) => setState(() => _group = v.first),
        ),
        const SizedBox(height: 12),
        TextField(
            controller: _source,
            style: white,
            decoration: box(
                _ai ? 'AI tool name' : 'Speaker ID, e.g. S01 (not a name)')),
        if (_ai)
          DropdownButton<String>(
            isExpanded: true,
            value: _file,
            hint: const Text('No files found', style: white),
            items: [
              for (final f in _files)
                DropdownMenuItem(value: f, child: Text(f.split('/').last)),
            ],
            onChanged: (v) => setState(() => _file = v),
          ),
        CheckboxListTile(
          value: _consent,
          onChanged: (v) => setState(() => _consent = v ?? false),
          title: Text(
              _ai
                  ? 'I made this AI file myself and may use this voice'
                  : 'This speaker agreed that the call is recorded',
              style: white),
        ),
        FilledButton.icon(
          onPressed: _busy ? null : _call,
          icon: const Icon(Icons.call),
          label: Text(_busy ? 'Please wait...' : 'Start labelled call'),
        ),
        const SizedBox(height: 8),
        Text(_message, style: const TextStyle(color: AppTheme.warning)),
        const Text('Keep each call at least 40 seconds.',
            style: AppTheme.bodySmall),
      ]),
    );
  }
}
