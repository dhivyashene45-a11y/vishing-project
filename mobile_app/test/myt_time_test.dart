import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/utils/myt_time.dart';

void main() {
  final utc = DateTime.utc(2026, 12, 3, 18, 42, 8);

  test('shows Malaysia time with a label', () {
    expect(formatMyt(utc), '2026-12-04 02:42:08 MYT (UTC+08:00)');
  });

  test('gives the same text for the phone\'s local time', () {
    expect(formatMyt(utc.toLocal()), formatMyt(utc));
  });

  test('handles summer and new year', () {
    expect(formatMyt(DateTime.utc(2026, 7, 1)),
        '2026-07-01 08:00:00 MYT (UTC+08:00)');
    expect(formatMyt(DateTime.utc(2026, 12, 31, 16)),
        '2027-01-01 00:00:00 MYT (UTC+08:00)');
  });

  test('file names use UTC', () {
    expect(utcFileStamp(utc.toLocal()), '2026-12-03T18-42-08Z');
  });
}
