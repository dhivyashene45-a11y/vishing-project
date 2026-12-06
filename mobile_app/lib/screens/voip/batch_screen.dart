import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_batch.dart';
import '../../services/voip/voip_call.dart';
import '../../theme/app_theme.dart';
import '../../utils/phone_format.dart';
import 'in_call_screen.dart';
import 'number_field.dart';

/// Simulated caller, batch mode (developer mode).
/// Phone A plays dataset and TTS clips into calls; phone B saves each clip as it was received.
/// The server chooses the clips and keeps the labels.
class BatchScreen extends StatefulWidget {
  const BatchScreen({super.key});

  @override
  State<BatchScreen> createState() => _BatchScreenState();
}

class _BatchScreenState extends State<BatchScreen> {
  static const _native = MethodChannel('com.example.vishing_shield/role');
  final _number = TextEditingController();
  bool _sender = true;
  String _group = 'train';
  int _perCall = 20;
  bool _running = false;
  bool _stop = false;
  Map<String, dynamic>? _progress;
  DateTime? _updated; // when the table was last loaded from the server
  String _progressError = '';
  Timer? _poll;
  String _message = '';
  int _calls = 0;

  @override
  void initState() {
    super.initState();
    _native.invokeMethod('keepScreenOn', {'on': true}).ignore();
    BatchReceiver.status.addListener(_redraw);
    SharedPreferences.getInstance().then((p) {
      if (mounted) {
        setState(() => _number.text = p.getString('batch_number') ?? '');
      }
    });
    _refresh();
    // The table used to load only once, so it kept the count from when the screen was opened.
    _poll = Timer.periodic(const Duration(seconds: 15), (_) => _refresh());
  }

  void _arm(bool on) {
    BatchReceiver.armed = on;
    debugPrint('[VS] batch receiver auto-answer ${on ? 'ON' : 'OFF'}');
  }

  String _testResult = '';

  int _seenUploads = BatchReceiver.uploaded + BatchReceiver.notCounted;

  void _redraw() {
    if (!mounted) return;
    setState(() {});
    // phone B: a clip was uploaded, so the counts changed
    final n = BatchReceiver.uploaded + BatchReceiver.notCounted;
    if (n != _seenUploads) {
      _seenUploads = n;
      _refresh();
    }
  }

  @override
  void dispose() {
    _poll?.cancel();
    _stop = true;
    BatchReceiver.armed = false;
    BatchReceiver.status.removeListener(_redraw);
    _native.invokeMethod('keepScreenOn', {'on': false}).ignore();
    _number.dispose();
    super.dispose();
  }

  bool _loading = false;

  Future<void> _refresh() async {
    if (_loading) return;
    _loading = true;
    try {
      final p = await VoipApi.batchProgress();
      if (mounted) {
        setState(() {
          _progress = p;
          _updated = DateTime.now();
          _progressError = '';
        });
      }
    } catch (e) {
      // keep the old table, but say that it is old
      if (mounted) setState(() => _progressError = _clean(e));
    } finally {
      _loading = false;
    }
  }

  String _clean(Object e) => e.toString().replaceFirst('Exception: ', '');

  bool get _groupDone {
    final c = _progress?['counts'] as Map?;
    if (c == null) return false;
    return ['real', 'ai'].every((l) {
      final x = c['${_group}_$l'] as Map;
      return x['received'] >= x['pool'];
    });
  }

  /// Calls phone B again and again until the group is complete or Stop is pressed.
  /// One call with 2 clips, to check that phone B saves them before a long run.
  Future<void> _test() async {
    await _refresh();
    final before = _received();
    await _run(testClips: 2);
    final saved = _received() - before;
    if (mounted) {
      setState(() => _testResult = saved >= 2
          ? 'Test passed: phone B saved $saved clips. You can start the batch.'
          : 'Test FAILED: phone B saved $saved of 2 clips. Check phone B and the backend log.');
    }
  }

  int _received() {
    final c = _progress?['counts'] as Map?;
    if (c == null) return 0;
    return [
      for (final g in ['train', 'dev', 'test'])
        for (final l in ['real', 'ai']) c['${g}_$l']['received'] as int
    ].fold(0, (a, b) => a + b);
  }

  Future<void> _run({int? testClips}) async {
    final number = normalizePhone(_number.text);
    if (number == null) {
      setState(() => _message = 'Enter the phone number of phone B.');
      return;
    }
    (await SharedPreferences.getInstance())
        .setString('batch_number', _number.text.trim());
    setState(() {
      _running = true;
      _stop = false;
      _message = '';
      _testResult = '';
    });
    var failures = 0;
    try {
      while (!_stop && mounted && !_groupDone) {
        if (VoipCall.active != null) {
          setState(() => _message = 'Another call is still open.');
          break;
        }
        final user = await VoipApi.lookup(number);
        final call = await VoipCall.start(user,
            batchGroup: _group, batchCount: testClips ?? _perCall);
        _calls++;
        if (!mounted) {
          await call.hangUp();
          break;
        }
        await Navigator.of(context)
            .push(MaterialPageRoute(builder: (_) => InCallScreen(call: call)));
        await Future.delayed(
            const Duration(seconds: 3)); // last upload from phone B
        await _refresh();
        final status = call.batch?.status ?? call.endReason;
        if (testClips != null) {
          setState(() => _message = 'Test call: $status');
          break;
        }
        if (status.contains('already received')) break;
        if (status.contains('saved no clips')) {
          setState(() => _message = status);
          break;
        }
        if (call.batch?.finished == true) {
          failures = 0;
        } else if (++failures >= 3) {
          setState(
              () => _message = 'Stopped after 3 failed calls. Last: $status');
          break;
        }
        if (mounted) setState(() => _message = 'Last call: $status');
        await Future.delayed(const Duration(seconds: 5));
      }
    } catch (e) {
      if (mounted) setState(() => _message = _clean(e));
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  Widget _counts() {
    final c = _progress?['counts'] as Map?;
    if (c == null) return const SizedBox.shrink();
    final rows = <TableRow>[
      const TableRow(children: [
        Text('Group', style: AppTheme.bodySmall),
        Text('Real', style: AppTheme.bodySmall),
        Text('AI', style: AppTheme.bodySmall),
        Text('Time left', style: AppTheme.bodySmall),
      ]),
      for (final g in ['train', 'dev', 'test'])
        TableRow(children: [
          Text(g, style: const TextStyle(color: Colors.white)),
          for (final l in ['real', 'ai'])
            Text('${c['${g}_$l']['received']} / ${c['${g}_$l']['pool']}',
                style: const TextStyle(color: Colors.white)),
          Text(
              '${((c['${g}_real']['minutesLeft'] as int) + (c['${g}_ai']['minutesLeft'] as int))} min',
              style: const TextStyle(color: Colors.white)),
        ]),
    ];
    final last = _progress?['last'] as Map?;
    final t = _updated;
    final when = t == null
        ? ''
        : '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}:'
            '${t.second.toString().padLeft(2, '0')}';
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Table(children: rows),
      Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Text(
            _progressError.isEmpty
                ? 'Updated $when (every 15 s)'
                : 'Not updated since $when: $_progressError',
            style: TextStyle(
                color:
                    _progressError.isEmpty ? Colors.white54 : AppTheme.warning,
                fontSize: 12)),
      ),
      if (last != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
              'Last clip: ${last['group']}, ${last['label']}, ${last['received_seconds']} s, '
              'speech ${last['speech_dbfs']} dBFS - '
              '${last['valid'] == 'yes' ? 'saved' : 'NOT COUNTED: ${last['problem']}'}',
              style: TextStyle(
                  color: last['valid'] == 'yes'
                      ? AppTheme.success
                      : AppTheme.warning)),
        ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppTheme.background,
      appBar: AppBar(
        title: const Text('Simulated caller - batch'),
        backgroundColor: AppTheme.surface,
        actions: [
          IconButton(onPressed: _refresh, icon: const Icon(Icons.refresh))
        ],
      ),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        _counts(),
        const SizedBox(height: 16),
        SegmentedButton<bool>(
          segments: const [
            ButtonSegment(value: true, label: Text('Phone A: send')),
            ButtonSegment(value: false, label: Text('Phone B: receive')),
          ],
          selected: {_sender},
          onSelectionChanged: _running
              ? null
              : (v) => setState(() {
                    _sender = v.first;
                    // receiving phone: answer simulated calls automatically from now on
                    _arm(!_sender);
                  }),
        ),
        const SizedBox(height: 16),
        if (_sender) ...[
          NumberField(controller: _number, label: 'Phone number of phone B'),
          const SizedBox(height: 12),
          SegmentedButton<String>(
            segments: const [
              ButtonSegment(value: 'train', label: Text('Train')),
              ButtonSegment(value: 'dev', label: Text('Dev')),
              ButtonSegment(value: 'test', label: Text('Test')),
            ],
            selected: {_group},
            onSelectionChanged:
                _running ? null : (v) => setState(() => _group = v.first),
          ),
          const SizedBox(height: 12),
          Row(children: [
            const Text('Clips per call', style: TextStyle(color: Colors.white)),
            Expanded(
              child: Slider(
                value: _perCall.toDouble(),
                min: 5,
                max: 40,
                divisions: 7,
                label: '$_perCall (about ${(_perCall * 42 / 60).round()} min)',
                onChanged: _running
                    ? null
                    : (v) => setState(() => _perCall = v.round()),
              ),
            ),
            Text('$_perCall', style: const TextStyle(color: Colors.white)),
          ]),
          const Text(
              'Plays dataset clips (ASVspoof, FoR) and your own TTS clips. No microphone is used. '
              'Calls phone B again until the group is complete. Keep both phones on a charger.',
              style: AppTheme.bodySmall),
          const SizedBox(height: 12),
          if (!_running) ...[
            OutlinedButton.icon(
                onPressed: _test,
                icon: const Icon(Icons.science),
                label: const Text('Test with 2 clips (about 1.5 min)')),
            const SizedBox(height: 8),
            FilledButton.icon(
                onPressed: _run,
                icon: const Icon(Icons.play_arrow),
                label: const Text('Start batch')),
            if (_testResult.isNotEmpty)
              Text(_testResult,
                  style: TextStyle(
                      color: _testResult.startsWith('Test passed')
                          ? AppTheme.success
                          : AppTheme.warning)),
          ] else
            FilledButton.icon(
                style:
                    FilledButton.styleFrom(backgroundColor: AppTheme.highRisk),
                onPressed: () {
                  setState(() => _stop = true);
                  VoipCall.active?.hangUp('Stopped by you');
                },
                icon: const Icon(Icons.stop),
                label: Text('Stop (call $_calls running)')),
        ] else ...[
          SwitchListTile(
            title: const Text('Receive batch calls',
                style: TextStyle(color: Colors.white)),
            subtitle: const Text(
                'While this is on and this screen is open, simulated calls are answered '
                'without a tap and every clip is saved on the server with its label.',
                style: AppTheme.bodySmall),
            value: BatchReceiver.armed,
            onChanged: (v) => setState(() => _arm(v)),
          ),
          Text(
              'Saved: ${BatchReceiver.uploaded}, not counted: ${BatchReceiver.notCounted}\n'
              '${BatchReceiver.status.value}',
              style: const TextStyle(color: Colors.white)),
        ],
        const SizedBox(height: 8),
        Text(_message, style: const TextStyle(color: AppTheme.warning)),
      ]),
    );
  }
}
