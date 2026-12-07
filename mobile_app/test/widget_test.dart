import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/main.dart';

void main() {
  testWidgets('app starts on the login screen', (WidgetTester tester) async {
    await tester.pumpWidget(const VishingShieldApp());
    await tester.pump();

    expect(find.text('Vishing Shield'), findsOneWidget);
    expect(find.widgetWithText(TextField, 'Email Address'), findsOneWidget);
    expect(find.widgetWithText(TextField, 'Password'), findsOneWidget);
    expect(find.text('Login'), findsOneWidget);
    expect(find.text('Sign Up'), findsOneWidget);
  });

  testWidgets('login asks for both fields before contacting Firebase',
      (WidgetTester tester) async {
    await tester.pumpWidget(const VishingShieldApp());
    await tester.pump();

    await tester.tap(find.text('Login'));
    await tester.pump();

    expect(find.text('Please enter your email and password.'), findsOneWidget);
  });
}
