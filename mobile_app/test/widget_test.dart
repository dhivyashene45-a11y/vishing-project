import 'package:flutter_test/flutter_test.dart';
// Remove unused import: import 'package:flutter/material.dart';
// Use package import instead of relative path
import 'package:vishing_app/main.dart';

void main() {
  testWidgets('Vishing app smoke test', (WidgetTester tester) async {
    // Build our app and trigger a frame.
    await tester.pumpWidget(const VishingShieldApp());

    // Verify that our app starts with the correct title
    expect(find.text('Vishing Detection System'), findsOneWidget);

    // Verify the connection button is present
    expect(find.text('Refresh'), findsOneWidget);

    // Verify quick action buttons are present
    expect(find.text('Test Call'), findsOneWidget);
    expect(find.text('History'), findsOneWidget);
  });
}
