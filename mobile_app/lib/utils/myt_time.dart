/// Time rule: stored in UTC, shown in Malaysia time with a label.
/// Malaysia is UTC+08:00 all year. The phone's own time zone is not used.
String formatMyt(DateTime time) {
  final t = time.toUtc().add(const Duration(hours: 8));
  String two(int n) => n.toString().padLeft(2, '0');
  return '${t.year}-${two(t.month)}-${two(t.day)} '
      '${two(t.hour)}:${two(t.minute)}:${two(t.second)} MYT (UTC+08:00)';
}

/// UTC time for file names, for example 2026-12-03T18-42-08Z.
String utcFileStamp(DateTime time) =>
    '${time.toUtc().toIso8601String().split('.').first.replaceAll(':', '-')}Z';
