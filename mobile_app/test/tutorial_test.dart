import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vishing_app/screens/tutorial_screen.dart';

/// A home page that opens the tutorial on first launch, as HomeScreen does.
class _Home extends StatefulWidget {
  const _Home({super.key});
  @override
  State<_Home> createState() => _HomeState();
}

class _HomeState extends State<_Home> {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance
        .addPostFrameCallback((_) => TutorialScreen.showIfFirstLaunch(context));
  }

  @override
  Widget build(BuildContext context) => const Scaffold(body: Text('home'));
}

void main() {
  testWidgets('first launch: three screens, Next, Done, then not again',
      (tester) async {
    SharedPreferences.setMockInitialValues({});
    await tester.pumpWidget(const MaterialApp(home: _Home()));
    await tester.pumpAndSettle();

    expect(find.text('Before you answer'), findsOneWidget);
    for (final level in ['LOW', 'MEDIUM', 'HIGH']) {
      expect(find.text(level), findsOneWidget);
    }
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    expect(find.text('Protected calls'), findsOneWidget);
    expect(find.textContaining('about 20 seconds of speech'), findsOneWidget);
    expect(find.textContaining('are not warnings'), findsOneWidget);
    await tester.tap(find.text('Next'));
    await tester.pumpAndSettle();
    expect(find.text('After a warning'), findsOneWidget);
    expect(find.textContaining('"What to do next"'), findsOneWidget);
    expect(find.textContaining('"Call 997"'), findsOneWidget);
    await tester.tap(find.text('Done'));
    await tester.pumpAndSettle();

    expect(find.text('home'), findsOneWidget);
    expect(
        (await SharedPreferences.getInstance()).getBool(TutorialScreen.seenKey),
        isTrue);

    // next launch: no tutorial
    await tester.pumpWidget(const MaterialApp(home: _Home(key: ValueKey(2))));
    await tester.pumpAndSettle();
    expect(find.text('Before you answer'), findsNothing);
  });

  testWidgets('Skip closes it and counts as seen', (tester) async {
    SharedPreferences.setMockInitialValues({});
    await tester.pumpWidget(const MaterialApp(home: _Home()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Skip'));
    await tester.pumpAndSettle();
    expect(find.text('home'), findsOneWidget);
    expect(
        (await SharedPreferences.getInstance()).getBool(TutorialScreen.seenKey),
        isTrue);
  });

  testWidgets('can be reopened after it was seen (Settings)', (tester) async {
    SharedPreferences.setMockInitialValues({TutorialScreen.seenKey: true});
    await tester.pumpWidget(const MaterialApp(home: TutorialScreen()));
    await tester.pumpAndSettle();
    expect(find.text('Before you answer'), findsOneWidget);
  });
}
