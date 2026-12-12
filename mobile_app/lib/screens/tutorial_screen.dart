import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../theme/app_theme.dart';

/// Three short screens shown once after the first sign-in (skippable). Settings >
/// "How Vishing Shield works" opens them again.
class TutorialScreen extends StatefulWidget {
  const TutorialScreen({super.key});

  static const seenKey = 'tutorial_seen';

  /// Opens the tutorial if this phone has not seen it yet.
  static Future<void> showIfFirstLaunch(BuildContext context) async {
    final p = await SharedPreferences.getInstance();
    if (p.getBool(seenKey) == true || !context.mounted) return;
    await Navigator.of(context).push(MaterialPageRoute(
        fullscreenDialog: true, builder: (_) => const TutorialScreen()));
  }

  @override
  State<TutorialScreen> createState() => _TutorialScreenState();
}

class _Page {
  final IconData icon;
  final String title;
  final List<Widget> body;
  const _Page(this.icon, this.title, this.body);
}

class _TutorialScreenState extends State<TutorialScreen> {
  final _pages = PageController();
  int _index = 0;

  static Widget _text(String s) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Text(s,
            style: const TextStyle(
                color: AppTheme.textSecondary, fontSize: 16, height: 1.4)),
      );

  static Widget _level(Color color, String level, String meaning) => Padding(
        padding: const EdgeInsets.only(bottom: 10),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Container(
            width: 84,
            padding: const EdgeInsets.symmetric(vertical: 4),
            alignment: Alignment.center,
            decoration: BoxDecoration(
                border: Border.all(color: color, width: 2),
                borderRadius: BorderRadius.circular(20)),
            child: Text(level,
                style: TextStyle(color: color, fontWeight: FontWeight.bold)),
          ),
          const SizedBox(width: 12),
          Expanded(
              child: Text(meaning,
                  style: const TextStyle(
                      color: AppTheme.textSecondary,
                      fontSize: 15,
                      height: 1.35))),
        ]),
      );

  static final _content = [
    _Page(Icons.notifications_active_outlined, 'Before you answer', [
      _text('When an unknown number calls, Vishing Shield checks the number '
          'and shows an alert while the phone rings.'),
      _level(AppTheme.lowRisk, 'LOW',
          'No warning signs. Still be careful with unknown callers.'),
      _level(AppTheme.mediumRisk, 'MEDIUM',
          'Something is unusual, for example a hidden number. Be careful.'),
      _level(AppTheme.highRisk, 'HIGH',
          "This number looks risky. If you answer, don't share personal details or codes."),
    ]),
    _Page(Icons.record_voice_over_outlined, 'Protected calls', [
      _text(
          'On calls made through Vishing Shield, the app also checks whether the '
          'voice may be computer-generated.'),
      _text('The result appears after about 20 seconds of speech.'),
      _text(
          '"Checking the voice" (analysing) and "Uncertain" are not warnings. '
          'They only mean there is not enough clear speech yet.'),
      _text(
          'A red warning appears only if the voice may be computer-generated.'),
    ]),
    _Page(Icons.shield_outlined, 'After a warning', [
      _text('Hang up. You can also block the number.'),
      _text('Open the call in Call History or Reports to see the report and '
          '"What to do next".'),
      _text(
          "Never share TAC, OTP or passwords, and don't send money because a caller told you to."),
      _text(
          'If you already shared details or sent money, press "Call 997" to reach '
          'the National Scam Response Centre (24 hours). It opens your phone app; you press Call.'),
    ]),
  ];

  Future<void> _finish() async {
    final p = await SharedPreferences.getInstance();
    await p.setBool(TutorialScreen.seenKey, true);
    if (mounted) Navigator.of(context).pop();
  }

  @override
  void dispose() {
    _pages.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final last = _index == _content.length - 1;
    return Scaffold(
      backgroundColor: AppTheme.background,
      body: SafeArea(
        child: Column(children: [
          Align(
            alignment: Alignment.centerRight,
            child: TextButton(onPressed: _finish, child: const Text('Skip')),
          ),
          Expanded(
            child: PageView(
              controller: _pages,
              onPageChanged: (i) => setState(() => _index = i),
              children: [
                for (final page in _content)
                  SingleChildScrollView(
                    padding: const EdgeInsets.symmetric(horizontal: 24),
                    child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Icon(page.icon,
                              size: 56, color: AppTheme.accentLight),
                          const SizedBox(height: 16),
                          Text(page.title,
                              style: const TextStyle(
                                  color: Colors.white,
                                  fontSize: 24,
                                  fontWeight: FontWeight.bold)),
                          const SizedBox(height: 16),
                          ...page.body,
                        ]),
                  ),
              ],
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(24),
            child: Row(children: [
              for (var i = 0; i < _content.length; i++)
                Container(
                  width: 8,
                  height: 8,
                  margin: const EdgeInsets.only(right: 6),
                  decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: i == _index ? Colors.white : Colors.white24),
                ),
              const Spacer(),
              FilledButton(
                onPressed: last
                    ? _finish
                    : () => _pages.nextPage(
                        duration: const Duration(milliseconds: 250),
                        curve: Curves.easeOut),
                child: Text(last ? 'Done' : 'Next'),
              ),
            ]),
          ),
        ]),
      ),
    );
  }
}
