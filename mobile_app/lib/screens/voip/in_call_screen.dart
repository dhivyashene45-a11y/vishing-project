import 'package:flutter/material.dart';
import '../../services/voip/voip_api.dart';
import '../../services/voip/voip_call.dart';
import '../../services/voip/voip_detector.dart';
import '../../theme/app_theme.dart';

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
      ]),
    );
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
    if (call.phase == CallPhase.ended && !_leaving && call.seconds == 0) {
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
      CallPhase.inCall => '${two(call.seconds ~/ 60)}:${two(call.seconds % 60)}',
      CallPhase.ended => call.endReason,
    };
  }

  (String, Color) get _risk {
    final d = call.detector;
    if (d == null) return ('Voice check is off', Colors.grey);
    final percent = '${(d.risk * 100).round()}%';
    return switch (d.state) {
      DetectionState.off => ('Voice check is off', Colors.grey),
      DetectionState.analysing => ('Analysing...', Colors.grey),
      DetectionState.silent => ('Waiting for speech', Colors.grey),
      DetectionState.lost => ('Voice check lost connection', Colors.grey),
      DetectionState.live when !d.verdictEnabled => (
          'Uncertain / not calibrated (score $percent, logged only)',
          Colors.grey
        ),
      DetectionState.live => d.risk >= 0.5
          ? ('AI-voice risk: $percent', AppTheme.highRisk)
          : d.risk >= 0.35
              ? ('AI-voice risk: $percent', AppTheme.mediumRisk)
              : ('AI-voice risk: $percent', AppTheme.lowRisk),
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
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(children: [
              if (d?.alerted == true)
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                      color: AppTheme.highRisk,
                      borderRadius: BorderRadius.circular(12)),
                  child: const Text(
                    '\u26A0 Possible AI-generated voice - do not share '
                    'OTP/banking details',
                    style: TextStyle(
                        color: Colors.white,
                        fontSize: 18,
                        fontWeight: FontWeight.bold),
                  ),
                ),
              const Spacer(),
              const Icon(Icons.account_circle, size: 96, color: Colors.white24),
              const SizedBox(height: 12),
              if (call.contactName.isNotEmpty)
                Text(call.contactName,
                    textAlign: TextAlign.center,
                    style: const TextStyle(color: Colors.white, fontSize: 22)),
              Text(call.peerNumber,
                  textAlign: TextAlign.center,
                  style: const TextStyle(color: Colors.white, fontSize: 20)),
              _badge(call.numberVerified),
              if (!call.isCaller) _precheck(),
              const SizedBox(height: 8),
              Text(_status, style: const TextStyle(color: Colors.white70)),
              if (call.sampleName != null)
                const Text('TEST MODE: playing a file, microphone off',
                    style: TextStyle(color: AppTheme.warning)),
              const SizedBox(height: 32),
              if (call.phase == CallPhase.inCall)
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                  decoration: BoxDecoration(
                      border: Border.all(color: riskColor, width: 2),
                      borderRadius: BorderRadius.circular(30)),
                  child: Text(riskText,
                      style: TextStyle(
                          color: riskColor,
                          fontSize: 18,
                          fontWeight: FontWeight.bold)),
                ),
              if (d != null && call.phase == CallPhase.inCall)
                Padding(
                  padding: const EdgeInsets.only(top: 8),
                  child: Text(
                      'Other person\'s volume: ${d.lastRms.toStringAsFixed(3)}'
                      '   Checks: ${d.updates}',
                      style: AppTheme.bodySmall),
                ),
              const Spacer(),
              if (call.phase == CallPhase.ended && call.seconds > 0)
                Row(mainAxisAlignment: MainAxisAlignment.spaceEvenly, children: [
                  OutlinedButton.icon(
                    onPressed: _reported ? null : _report,
                    icon: const Icon(Icons.flag_outlined),
                    label: Text(_reported ? 'Reported' : 'Report this number'),
                  ),
                  FilledButton(
                      onPressed: () => Navigator.of(context).pop(),
                      child: const Text('Close')),
                ]),
              if (call.phase != CallPhase.ended)
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                  children: incoming
                      ? [
                          _button(Icons.call_end, 'Decline', call.decline,
                              color: AppTheme.highRisk),
                          _button(Icons.call, 'Accept', call.accept,
                              color: AppTheme.success),
                        ]
                      : [
                          _button(call.muted ? Icons.mic_off : Icons.mic,
                              call.muted ? 'Unmute' : 'Mute', call.toggleMute),
                          _button(Icons.call_end, 'End', call.hangUp,
                              color: AppTheme.highRisk),
                          _button(
                              call.speaker ? Icons.volume_up : Icons.hearing,
                              call.speaker ? 'Speaker' : 'Earpiece',
                              call.toggleSpeaker),
                        ],
                ),
            ]),
          ),
        ),
      ),
    );
  }
}
