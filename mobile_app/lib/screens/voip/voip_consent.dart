import 'package:flutter/material.dart';
import '../../services/voip/voip_settings.dart';

/// Asks once, before the first in-app call.
Future<void> askVoipConsent(BuildContext context) async {
  if (await VoipSettings.detectionEnabled() != null || !context.mounted) {
    return;
  }
  final yes = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (context) => AlertDialog(
      title: const Text('Check calls for AI voices?'),
      content: const SingleChildScrollView(
        child: Text(
          'During in-app calls, the other person\'s voice is sent to the '
          'Vishing Shield server and checked for signs of an AI voice.\n\n'
          'Saved: the risk scores, times and who was in the call. '
          'The audio is not saved.\n\n'
          'Who can see it: you, and the investigator only if you turn on '
          'sharing in Settings.\n\n'
          'Please tell the other person that their voice is checked. Voice '
          'data is personal data under Malaysia\'s Personal Data Protection '
          'Act 2010 (PDPA).\n\n'
          'The check can be wrong. You can turn it off in Settings.',
        ),
      ),
      actions: [
        TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('No, keep it off')),
        FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Yes, check calls')),
      ],
    ),
  );
  if (yes != null) await VoipSettings.setDetectionEnabled(yes);
}
