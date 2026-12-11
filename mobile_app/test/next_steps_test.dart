import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/widgets/next_steps.dart';

Widget _app(Widget child) =>
    MaterialApp(home: Scaffold(body: SingleChildScrollView(child: child)));

void main() {
  testWidgets('AI-voice alert: plain warning with Hang up and Block number',
      (tester) async {
    var hungUp = 0, blocked = 0;
    await tester.pumpWidget(_app(
        AiVoiceAlertCard(onHangUp: () => hungUp++, onBlock: () => blocked++)));

    expect(find.text(SafetyText.aiVoice), findsOneWidget);
    expect(find.textContaining('computer-generated'), findsOneWidget);
    await tester.tap(find.text('Hang up'));
    await tester.tap(find.text('Block number'));
    expect((hungUp, blocked), (1, 1));
  });

  testWidgets('risky number line for a HIGH pre-call risk', (tester) async {
    await tester.pumpWidget(_app(const RiskyNumberLine()));
    expect(
        find.text(
            "This number looks risky. If you answer, don't share personal details or codes."),
        findsOneWidget);
  });

  testWidgets(
      'What to do next: five steps, Call 997 opens the dialler, Block number',
      (tester) async {
    final dialled = <String>[], blocked = <String>[];
    await tester.pumpWidget(_app(NextStepsChecklist(
      number: '+60123456789',
      openDialler: (n) async => dialled.add(n),
      block: (n) async => blocked.add(n),
    )));

    expect(find.text('What to do next'), findsOneWidget);
    for (final step in SafetyText.nextSteps) {
      expect(find.text(step), findsOneWidget);
    }
    expect(find.textContaining('NSRC 997'), findsOneWidget);

    await tester.tap(find.text('Call 997'));
    await tester.tap(find.text('Block number'));
    await tester.pump();
    expect(dialled, ['997']);
    expect(blocked, ['+60123456789']);
    expect(find.text('+60123456789 is blocked. Its calls will not ring.'),
        findsOneWidget);
  });

  testWidgets('no Block button when the number is hidden', (tester) async {
    await tester.pumpWidget(_app(const NextStepsChecklist(number: 'Unknown')));
    expect(find.text('Call 997'), findsOneWidget);
    expect(find.text('Block number'), findsNothing);
  });

  test('Call 997 only opens the dialler (never places the call)', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    final calls = <MethodCall>[];
    TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(
            const MethodChannel('com.example.vishing_shield/role'),
            (call) async {
      calls.add(call);
      return true;
    });
    await PhoneActions.openDialler(SafetyText.nsrcNumber);
    expect(calls.single.method, 'openDialer');
    expect(calls.single.arguments, {'number': '997'});
  });

  test('which calls get "What to do next"', () {
    expect(needsNextSteps({'isSpoofed': true}), isTrue); // AI likely
    expect(needsNextSteps({'status': 'High'}), isTrue);
    expect(
        needsNextSteps({
          'status': 'Normal',
          'preCallRisk': {'level': 'medium'}
        }),
        isTrue);
    expect(
        needsNextSteps({
          'status': 'Not analysed',
          'preCallRisk': {'level': 'high'}
        }),
        isTrue);
    expect(
        needsNextSteps({
          'status': 'Normal',
          'preCallRisk': {'level': 'low'}
        }),
        isFalse);
    expect(needsNextSteps({'status': 'Uncertain'}), isFalse);
  });
}
