import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/services/scam_list.dart';

void main() {
  const json = '[{"number":"+60123456789","caseId":"VS-2026-0001"},'
      '{"number":"+447700900123","caseId":null},{"bad":1}]';

  test('parses the downloaded list and skips bad entries', () {
    final list = ScamList.parse(json);
    expect(list.map((e) => e.number), ['+60123456789', '+447700900123']);
    expect(ScamList.parse('not json'), isEmpty);
  });

  test('matches a listed number in any format', () {
    final list = ScamList.parse(json);
    expect(ScamList.match(list, {}, '012-345 6789')?.caseId, 'VS-2026-0001');
    expect(ScamList.match(list, {}, '0044 7700 900123')?.number, '+447700900123');
    expect(ScamList.match(list, {}, '012-345 6780'), isNull);
    expect(ScamList.match(list, {}, 'Unknown Number'), isNull);
  });

  test('"Allow this number" overrides the blocklist on this phone', () {
    final list = ScamList.parse(json);
    final allowed = ScamList.parseAllowed('["0123456789"]');
    expect(ScamList.match(list, allowed, '+60123456789'), isNull);
    expect(ScamList.match(list, allowed, '+447700900123'), isNotNull);
  });

  test("an entry that is the phone's own number is never applied", () {
    final list = ScamList.parse(json);
    expect(ScamList.match(list, {}, '012-345 6789', own: '+60 12-345 6789'), isNull);
    expect(ScamList.match(list, {}, '+447700900123', own: '0123456789'), isNotNull);
    expect(ScamList.withoutOwn(list, '0123456789').map((e) => e.number), ['+447700900123']);
    expect(ScamList.withoutOwn(list, null).length, 2);
    expect(ScamList.withoutOwn(list, 'Unknown').length, 2);
  });

  test('call history text names the case', () {
    final list = ScamList.parse(json);
    expect(list[0].blockedReason, 'Blocked: flagged by investigator (VS-2026-0001)');
    expect(list[1].blockedReason, 'Blocked: flagged by investigator');
  });

  test('syncs once a day', () {
    final now = DateTime(2026, 12, 9, 12);
    expect(ScamList.due(null, now), isTrue);
    expect(ScamList.due(now.subtract(const Duration(hours: 23)).millisecondsSinceEpoch, now), isFalse);
    expect(ScamList.due(now.subtract(const Duration(hours: 25)).millisecondsSinceEpoch, now), isTrue);
  });
}
