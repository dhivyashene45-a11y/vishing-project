import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/services/scam_list.dart';
import 'package:vishing_app/utils/phone_format.dart';

/// test/phone_formats.txt: the same table the Kotlin and Python tests read.
Map<String, String?> formatCases() {
  final cases = <String, String?>{};
  for (final line in File('test/phone_formats.txt').readAsLinesSync()) {
    if (line.trim().isEmpty || line.startsWith('#')) continue;
    final i = line.lastIndexOf('|');
    final raw = line.substring(0, i).trim();
    final want = line.substring(i + 1).trim();
    cases[raw == '<empty>' ? '' : raw] = want == '-' ? null : want;
  }
  return cases;
}

void main() {
  test('shared format table (same as Kotlin and the backend)', () {
    final cases = formatCases();
    expect(cases.length, greaterThan(20));
    cases.forEach((raw, want) =>
        expect(normalizePhone(raw), want, reason: 'raw "$raw"'));
  });

  test('no-break spaces from copied numbers are removed', () {
    expect(normalizePhone('+60 11 1239 7026'), '+601112397026');
  });

  test('blocklist matches every format of the same number', () {
    const list = [FlaggedNumber('+601112397026', 'VS-2026-0001')];
    formatCases().forEach((raw, want) {
      final hit = ScamList.match(list, {}, raw);
      expect(hit?.caseId, want == '+601112397026' ? 'VS-2026-0001' : null,
          reason: 'raw "$raw"');
    });
  });

  test('blocklist stored in another format still matches', () {
    const list = [FlaggedNumber('011-1239 7026', null)];
    expect(ScamList.match(list, {}, '+601112397026'), isNotNull);
    expect(ScamList.match(list, {'+60 11 1239 7026'}, '01112397026'), isNull,
        reason: 'allowed by the user, in another format');
  });
}
