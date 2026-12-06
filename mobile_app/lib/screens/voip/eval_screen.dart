import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_call.dart';
import '../../services/voip/voip_samples.dart';
import '../../services/voip/voip_settings.dart';
import '../../theme/app_theme.dart';
import '../../utils/phone_format.dart';
import 'in_call_screen.dart';
import 'number_field.dart';

/// Makes labelled test calls. The server saves the audio and the label.
class EvalScreen extends StatefulWidget {
  const EvalScreen({super.key});

  @override
  State<EvalScreen> createState() => _EvalScreenState();
}

class _EvalScreenState extends State<EvalScreen> {
  final _number = TextEditingController();
  final _source = TextEditingController();
  final _peer = TextEditingController();
  bool _peerConsent = false;
  bool _ai = false;
  String _group = 'dev';
  bool _consent = false;
  bool _busy = false;
  List<VoipSample> _clips = [];
  VoipSample? _clip;
  Set<String> _used = {};
  Map<String, dynamic>? _progress;
  String _message = '';

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final prefs = await SharedPreferences.getInstance();
    // Clips from the playlist only: files inside the app are dataset clips.
    final clips =
        (await VoipSamples.list()).where((c) => c.group.isNotEmpty).toList();
    if (!mounted) return;
    setState(() {
      _number.text = prefs.getString('eval_number') ?? '';
      _clips = clips;
    });
    await _refresh();
  }

  Future<void> _refresh() async {
    try {
      final p = await VoipApi.evalProgress();
      if (mounted) {
        setState(() {
          _progress = p;
          _used = {...(p['used'] as List? ?? const []).cast<String>()};
        });
      }
    } catch (e) {
      if (mounted) setState(() => _message = _clean(e));
    }
  }

  String _clean(Object e) => e.toString().replaceFirst('Exception: ', '');

  String? get _missing {
    if (normalizePhone(_number.text) == null) {
      return 'Enter the phone number of phone B.';
    }
    if (!_ai && _source.text.trim().isEmpty) return 'Enter the speaker ID.';
    if (_ai && _clip == null) {
      return _clips.isEmpty
          ? 'Copy the clips first: python ai_clips.py push'
          : 'Choose a clip.';
    }
    if (!_consent) return 'Tick the permission box.';
    if (!_ai && _peer.text.trim().isNotEmpty && !_peerConsent) {
      return 'Tick the permission box for the person on phone B, or clear their ID.';
    }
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
      await prefs.setString('eval_number', _number.text.trim());
      final user = await VoipApi.lookup(normalizePhone(_number.text)!);
      final sample = _ai ? _clip : null;
      final call = await VoipCall.start(
        user,
        sampleName: sample?.path,
        beforeRinging: (id) => VoipApi.evalLabel({
          'callId': id,
          'label': _ai ? 'ai' : 'real',
          'sourceId': sample?.tool ?? _source.text.trim(),
          'fileName': sample?.name ?? '',
          'group': _group,
          'consent': _consent,
          if (!_ai && _peerConsent) 'peerSourceId': _peer.text.trim(),
          if (!_ai && _peerConsent) 'peerConsent': true,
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
      if (!_ai) {
        _consent = false; // ask again for the next people
        _peerConsent = false;
      }
      await _refresh();
    } catch (e) {
      if (mounted) setState(() => _message = _clean(e));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Clips of the chosen group, not yet used first.
  List<VoipSample> get _groupClips => _clips
      .where((c) => c.group == _group)
      .toList()
    ..sort((a, b) =>
        (_used.contains(a.name) ? 1 : 0) - (_used.contains(b.name) ? 1 : 0));

  @override
  void dispose() {
    _number.dispose();
    _source.dispose();
    _peer.dispose();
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
        NumberField(controller: _number, label: 'Phone number of phone B'),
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
            _clip = null;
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
          onSelectionChanged: (v) => setState(() {
            _group = v.first;
            _clip = null;
          }),
        ),
        const SizedBox(height: 12),
        if (!_ai)
          TextField(
              controller: _source,
              style: white,
              decoration: box('Speaker ID, e.g. S01 (not a name)')),
        if (_ai)
          DropdownButton<VoipSample>(
            isExpanded: true,
            value: _clip,
            hint: Text(
                _groupClips.isEmpty
                    ? 'No $_group clips on this phone'
                    : 'Choose a $_group clip',
                style: white),
            items: [
              for (final c in _groupClips)
                DropdownMenuItem(
                  value: c,
                  child: Text(
                      '${_used.contains(c.name) ? '[done] ' : ''}${c.title}',
                      overflow: TextOverflow.ellipsis),
                ),
            ],
            onChanged: (v) => setState(() => _clip = v),
          ),
        if (!_ai) ...[
          const SizedBox(height: 8),
          TextField(
              controller: _peer,
              style: white,
              decoration: box('Speaker on phone B, e.g. S02 (optional)')),
          CheckboxListTile(
            value: _peerConsent,
            onChanged: (v) => setState(() => _peerConsent = v ?? false),
            title: const Text(
                'The person on phone B agreed too (their voice is saved as a second real sample)',
                style: white),
          ),
        ],
        if (_ai && _clip != null)
          Text('Tool: ${_clip!.tool}. The tool and group come from the clip list.',
              style: AppTheme.bodySmall),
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
