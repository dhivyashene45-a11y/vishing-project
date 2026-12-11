import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../theme/app_theme.dart';

/// "What to do next" for people who are not technical: short, plain English, no scores or jargon.
/// The same words are used on every screen (and in the SIM notification, VishingCallScreeningService).
class SafetyText {
  static const aiVoice =
      "This voice may be computer-generated. Don't share codes or passwords, "
      "and don't send money. Hang up and call the organisation's official number.";
  static const riskyNumber =
      "This number looks risky. If you answer, don't share personal details or codes.";
  static const nextSteps = [
    "Don't share TAC, OTP or passwords. Banks never ask for them on a call.",
    "Don't transfer money because a caller told you to.",
    'Call your bank on the number on your card or its official website.',
    'If you already shared details or sent money, call NSRC 997 right away (24 hours).',
    'Tell family members, especially older relatives.',
  ];
  static const nsrcNumber = '997';
}

/// Opens the dialler and keeps the user's own block list (on this phone, MainActivity).
class PhoneActions {
  static const _native = MethodChannel('com.example.vishing_shield/role');

  /// Opens the phone app with [number] filled in. The user presses Call; nothing is dialled here.
  static Future<void> openDialler(String number) =>
      _native.invokeMethod('openDialer', {'number': number});

  /// Calls from [number] are rejected from now on (SIM calls before they ring, in-app calls too).
  static Future<void> block(String number) =>
      _native.invokeMethod('blockNumber', {'number': number});

  static Future<bool> isBlocked(String number) async {
    try {
      return await _native
              .invokeMethod<bool>('isBlocked', {'number': number}) ??
          false;
    } catch (_) {
      return false;
    }
  }
}

/// Blocks [number] and says so in plain words.
Future<void> blockWithMessage(BuildContext context, String number,
    {Future<void> Function(String)? block}) async {
  final messenger = ScaffoldMessenger.maybeOf(context);
  try {
    await (block ?? PhoneActions.block)(number);
    messenger?.showSnackBar(SnackBar(
        content: Text('$number is blocked. Its calls will not ring.')));
  } catch (_) {
    messenger?.showSnackBar(const SnackBar(
        content: Text('Could not block the number. Please try again.')));
  }
}

/// Red card during a protected call when the voice check says "AI likely".
class AiVoiceAlertCard extends StatelessWidget {
  final VoidCallback onHangUp;
  final VoidCallback onBlock;
  const AiVoiceAlertCard(
      {super.key, required this.onHangUp, required this.onBlock});

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
          color: AppTheme.highRisk, borderRadius: BorderRadius.circular(12)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Row(children: [
          Icon(Icons.warning_amber_rounded, color: Colors.white),
          SizedBox(width: 8),
          Text('Warning',
              style: TextStyle(
                  color: Colors.white,
                  fontSize: 18,
                  fontWeight: FontWeight.bold)),
        ]),
        const SizedBox(height: 8),
        const Text(SafetyText.aiVoice,
            style: TextStyle(color: Colors.white, fontSize: 16, height: 1.35)),
        const SizedBox(height: 12),
        Row(children: [
          Expanded(
            child: FilledButton.icon(
              onPressed: onHangUp,
              style: FilledButton.styleFrom(
                  backgroundColor: Colors.white,
                  foregroundColor: AppTheme.highRisk),
              icon: const Icon(Icons.call_end),
              label: const Text('Hang up'),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: OutlinedButton.icon(
              onPressed: onBlock,
              style: OutlinedButton.styleFrom(
                  foregroundColor: Colors.white,
                  side: const BorderSide(color: Colors.white)),
              icon: const Icon(Icons.block),
              label: const Text('Block number'),
            ),
          ),
        ]),
      ]),
    );
  }
}

/// One line under a HIGH pre-call risk (protected call ringing screen).
class RiskyNumberLine extends StatelessWidget {
  const RiskyNumberLine({super.key});

  @override
  Widget build(BuildContext context) => const Padding(
        padding: EdgeInsets.only(top: 6),
        child: Text(SafetyText.riskyNumber,
            textAlign: TextAlign.center,
            style: TextStyle(
                color: Colors.white, fontWeight: FontWeight.w600, height: 1.3)),
      );
}

/// "What to do next" checklist for MEDIUM/HIGH risk or AI-likely calls (call report details).
class NextStepsChecklist extends StatelessWidget {
  final String number;
  final Future<void> Function(String)?
      openDialler; // for tests; default opens the phone app
  final Future<void> Function(String)? block;
  const NextStepsChecklist(
      {super.key, required this.number, this.openDialler, this.block});

  bool get _canBlock => RegExp(r'\d{3,}').hasMatch(number);

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppTheme.mediumRisk.withValues(alpha: 0.08),
        border: Border.all(color: AppTheme.mediumRisk.withValues(alpha: 0.5)),
        borderRadius: BorderRadius.circular(12),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('What to do next',
            style: TextStyle(
                color: Colors.white,
                fontSize: 16,
                fontWeight: FontWeight.bold)),
        const SizedBox(height: 8),
        for (final step in SafetyText.nextSteps)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Padding(
                padding: EdgeInsets.only(top: 2),
                child: Icon(Icons.check_circle_outline,
                    size: 18, color: AppTheme.mediumRisk),
              ),
              const SizedBox(width: 8),
              Expanded(
                  child: Text(step,
                      style: const TextStyle(
                          color: Colors.white70, height: 1.35))),
            ]),
          ),
        const SizedBox(height: 6),
        Wrap(spacing: 12, runSpacing: 8, children: [
          FilledButton.icon(
            onPressed: () => (openDialler ??
                PhoneActions.openDialler)(SafetyText.nsrcNumber),
            style: FilledButton.styleFrom(backgroundColor: AppTheme.highRisk),
            icon: const Icon(Icons.phone),
            label: const Text('Call 997'),
          ),
          if (_canBlock)
            OutlinedButton.icon(
              onPressed: () => blockWithMessage(context, number, block: block),
              style: OutlinedButton.styleFrom(foregroundColor: Colors.white),
              icon: const Icon(Icons.block),
              label: const Text('Block number'),
            ),
        ]),
      ]),
    );
  }
}

/// MEDIUM/HIGH risk or an AI-likely voice: the call report shows "What to do next".
bool needsNextSteps(Map<String, dynamic> log) {
  final status = (log['status'] ?? '').toString().toLowerCase();
  final pre = log['preCallRisk'];
  final level = pre is Map ? (pre['level'] ?? '').toString().toLowerCase() : '';
  return log['isSpoofed'] == true ||
      status == 'high' ||
      status == 'medium' ||
      level == 'high' ||
      level == 'medium';
}
