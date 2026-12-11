import 'package:flutter/material.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_batch.dart';
import '../../services/voip/voip_call.dart';
import '../../services/voip/voip_detector.dart';
import '../../theme/app_theme.dart';
import '../../utils/dev_mode.dart';
import '../../widgets/next_steps.dart';

class InCallScreen extends StatefulWidget {
  final VoipCall call;
  const InCallScreen({super.key, required this.call});

  @override
  State<InCallScreen> createState() => _InCallScreenState();
}

class _InCallScreenState extends State<InCallScreen> {
  VoipCall get call => widget.call;
  bool _leaving = false;
  bool _reported = false;

  Future<void> _report() async {
    try {
      await VoipApi.report(call.peerNumber, 'Reported after an in-app call');
      if (mounted) setState(() => _reported = true);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
            content: Text(e.toString().replaceFirst('Exception: ', ''))));
      }
    }
  }

  Widget _badge(bool verified) => Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Icon(verified ? Icons.verified : Icons.help_outline,
              size: 16, color: verified ? AppTheme.success : AppTheme.warning),
          const SizedBox(width: 4),
          Text(verified ? 'Verified number' : 'Not verified',
              style: TextStyle(
                  color: verified ? AppTheme.success : AppTheme.warning)),
        ]),
      );

  /// Module 1: pre-call risk of the caller's number.
  Widget _precheck() {
    final p = call.precheck;
    if (p == null) {
      return const Padding(
          padding: EdgeInsets.only(top: 12),
          child: Text('Checking the number...', style: AppTheme.bodySmall));
    }
    final level = p['level'] as String;
    final color = switch (level) {
      'high' => AppTheme.highRisk,
      'medium' => AppTheme.mediumRisk,
      'low' => AppTheme.lowRisk,
      _ => Colors.grey,
    };
    return Container(
      margin: const EdgeInsets.only(top: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
          border: Border.all(color: color),
          borderRadius: BorderRadius.circular(12)),
      child: Column(children: [
        Text('Number risk: ${level.toUpperCase()}',
            style: TextStyle(color: color, fontWeight: FontWeight.bold)),
        for (final r in (p['reasons'] as List).cast<String>())
          Text(r, style: AppTheme.bodySmall, textAlign: TextAlign.center),
        if (level == 'high') const RiskyNumberLine(),
      ]),
    );
  }

  /// The voice check says "AI likely" (the alert stays for the rest of the call).
  bool get _aiLikely {
    final d = call.detector;
    return d != null &&
        call.phase == CallPhase.inCall &&
        d.state == DetectionState.live &&
        d.verdictEnabled &&
        (d.alerted || d.callVerdict == 'AI likely');
  }

  Future<void> _blockAndHangUp() async {
    await blockWithMessage(context, call.peerNumber);
    await call.hangUp();
  }

  @override
  void initState() {
    super.initState();
    call.addListener(_onChange);
  }

  void _onChange() {
    if (!mounted) return;
    setState(() {});
    // Calls that were never answered close by themselves; answered calls offer "Report".
    // Batch calls (simulated caller) always close by themselves.
    if (call.phase == CallPhase.ended &&
        !_leaving &&
        (call.seconds == 0 || call.autoClose)) {
      _leaving = true;
      Future.delayed(const Duration(seconds: 2), () {
        if (mounted) Navigator.of(context).pop();
      });
    }
  }

  @override
  void dispose() {
    call.removeListener(_onChange);
    call.hangUp().whenComplete(call.dispose);
    super.dispose();
  }

  String get _status {
    String two(int n) => n.toString().padLeft(2, '0');
    return switch (call.phase) {
      CallPhase.ringing => call.isCaller ? 'Calling...' : 'Incoming call',
      CallPhase.connecting => 'Connecting...',
      CallPhase.inCall =>
        '${two(call.seconds ~/ 60)}:${two(call.seconds % 60)}',
      CallPhase.ended => call.endReason,
    };
  }

  /// Plain English for everyone; the score is added only in developer mode (never in release).
  (String, Color) get _risk {
    final d = call.detector;
    if (d == null) return ('Voice check is off', Colors.grey);
    final dev = DevMode.on.value;
    final score = dev ? ' (risk ${(d.risk * 100).round()}%)' : '';
    return switch (d.state) {
      DetectionState.off => ('Voice check is off', Colors.grey),
      DetectionState.analysing => ('Checking the voice...', Colors.grey),
      DetectionState.silent => ('Waiting for speech', Colors.grey),
      DetectionState.poor => (
          dev
              ? 'Poor audio (${d.poorReason}) - not used as evidence'
              : 'Uncertain - the sound is too poor to check',
          Colors.grey
        ),
      DetectionState.lost => (
          d.serverMessage.isNotEmpty
              ? 'Voice check stopped: ${d.serverMessage}'
              : 'Voice check lost connection',
          Colors.grey
        ),
      DetectionState.live when !d.verdictEnabled => (
          'Uncertain$score',
          Colors.grey
        ),
      // the alert was given: stays 'AI likely' (the server rule fires once per call)
      DetectionState.live when d.alerted || d.callVerdict == 'AI likely' => (
          'AI likely$score',
          AppTheme.highRisk
        ),
      DetectionState.live when d.goodSeconds < 20 => (
          dev
              ? 'Uncertain - listening... ${d.goodSeconds.round()} of 20 s of clear speech'
              : 'Uncertain - still listening...',
          Colors.grey
        ),
      DetectionState.live when d.callVerdict == 'Human likely' => (
          'Human likely$score',
          AppTheme.lowRisk
        ),
      DetectionState.live => ('Uncertain$score', Colors.grey),
    };
  }

  Widget _button(IconData icon, String label, VoidCallback onTap,
      {Color color = AppTheme.border}) {
    return Column(mainAxisSize: MainAxisSize.min, children: [
      IconButton.filled(
        onPressed: onTap,
        icon: Icon(icon, color: Colors.white),
        iconSize: 30,
        style: IconButton.styleFrom(
            backgroundColor: color, padding: const EdgeInsets.all(18)),
      ),
      const SizedBox(height: 6),
      Text(label, style: AppTheme.bodySmall),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final (riskText, riskColor) = _risk;
    final d = call.detector;
    final incoming = call.phase == CallPhase.ringing && !call.isCaller;
    return PopScope(
      canPop: call.phase == CallPhase.ended,
      child: Scaffold(
        backgroundColor: AppTheme.background,
        body: SafeArea(
          // Scrolls only when the content (e.g. the AI-voice card) is taller than the screen.
          child: LayoutBuilder(
              builder: (context, box) => SingleChildScrollView(
                  child: ConstrainedBox(
                      constraints: BoxConstraints(minHeight: box.maxHeight),
                      child: IntrinsicHeight(
                          child: Padding(
                        padding: const EdgeInsets.all(24),
                        child: Column(children: [
                          if (_aiLikely)
                            AiVoiceAlertCard(
                                onHangUp: () => call.hangUp(),
                                onBlock: _blockAndHangUp),
                          const Spacer(),
                          const Icon(Icons.account_circle,
                              size: 96, color: Colors.white24),
                          const SizedBox(height: 12),
                          if (call.contactName.isNotEmpty)
                            Text(call.contactName,
                                textAlign: TextAlign.center,
                                style: const TextStyle(
                                    color: Colors.white, fontSize: 22)),
                          Text(call.peerNumber,
                              textAlign: TextAlign.center,
                              style: const TextStyle(
                                  color: Colors.white, fontSize: 20)),
                          _badge(call.numberVerified),
                          if (!call.isCaller) _precheck(),
                          const SizedBox(height: 8),
                          Text(_status,
                              style: const TextStyle(color: Colors.white70)),
                          if (call.sampleName != null)
                            const Text(
                                'TEST MODE: playing a file, microphone off',
                                style: TextStyle(color: AppTheme.warning)),
                          if (call.phase == CallPhase.inCall &&
                              !call.simulated) ...[
                            const SizedBox(height: 8),
                            Row(children: [
                              const Icon(Icons.mic,
                                  size: 18, color: Colors.white54),
                              const SizedBox(width: 8),
                              Expanded(
                                child: LinearProgressIndicator(
                                    value:
                                        (call.micLevel / 255).clamp(0.0, 1.0),
                                    color: call.micQuiet
                                        ? AppTheme.warning
                                        : AppTheme.success,
                                    backgroundColor: Colors.white12),
                              ),
                            ]),
                            if (call.micQuiet)
                              const Text(
                                  'Your voice is very quiet - hold the phone closer',
                                  style: TextStyle(color: AppTheme.warning)),
                          ],
                          if (call.batch != null)
                            Text('BATCH: ${call.batch!.status}',
                                textAlign: TextAlign.center,
                                style:
                                    const TextStyle(color: AppTheme.warning)),
                          if (call.batchReceiver != null &&
                              (call.autoAnswered ||
                                  call.batchReceiver!.active)) ...[
                            Text(
                                call.batchReceiver!.active
                                    ? call.batchReceiver!.summary
                                    : 'Batch: waiting for the first clip...',
                                textAlign: TextAlign.center,
                                style: const TextStyle(
                                    color: AppTheme.warning,
                                    fontWeight: FontWeight.bold)),
                            ValueListenableBuilder<String>(
                                valueListenable: BatchReceiver.status,
                                builder: (_, text, __) => Text(text,
                                    textAlign: TextAlign.center,
                                    style: AppTheme.bodySmall)),
                          ],
                          const SizedBox(height: 32),
                          if (call.phase == CallPhase.inCall)
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 18, vertical: 12),
                              decoration: BoxDecoration(
                                  border:
                                      Border.all(color: riskColor, width: 2),
                                  borderRadius: BorderRadius.circular(30)),
                              child: Text(riskText,
                                  style: TextStyle(
                                      color: riskColor,
                                      fontSize: 18,
                                      fontWeight: FontWeight.bold)),
                            ),
                          if (d != null &&
                              call.phase == CallPhase.inCall &&
                              DevMode.on.value)
                            Padding(
                              padding: const EdgeInsets.only(top: 8),
                              child: Text(
                                  'Other person\'s volume: ${d.lastRms.toStringAsFixed(3)}'
                                  '   Checks: ${d.updates}',
                                  style: AppTheme.bodySmall),
                            ),
                          const Spacer(),
                          if (call.phase == CallPhase.ended && call.seconds > 0)
                            Row(
                                mainAxisAlignment:
                                    MainAxisAlignment.spaceEvenly,
                                children: [
                                  OutlinedButton.icon(
                                    onPressed: _reported ? null : _report,
                                    icon: const Icon(Icons.flag_outlined),
                                    label: Text(_reported
                                        ? 'Reported'
                                        : 'Report this number'),
                                  ),
                                  FilledButton(
                                      onPressed: () =>
                                          Navigator.of(context).pop(),
                                      child: const Text('Close')),
                                ]),
                          if (call.phase != CallPhase.ended)
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                              children: incoming
                                  ? [
                                      _button(Icons.call_end, 'Decline',
                                          call.decline,
                                          color: AppTheme.highRisk),
                                      _button(Icons.call, 'Accept', call.accept,
                                          color: AppTheme.success),
                                    ]
                                  : [
                                      _button(
                                          call.muted
                                              ? Icons.mic_off
                                              : Icons.mic,
                                          call.muted ? 'Unmute' : 'Mute',
                                          call.toggleMute),
                                      _button(
                                          Icons.call_end, 'End', call.hangUp,
                                          color: AppTheme.highRisk),
                                      _button(
                                          call.speaker
                                              ? Icons.volume_up
                                              : Icons.hearing,
                                          call.speaker ? 'Speaker' : 'Earpiece',
                                          call.toggleSpeaker),
                                    ],
                            ),
                        ]),
                      ))))),
        ),
      ),
    );
  }
}
