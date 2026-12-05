import 'package:flutter_test/flutter_test.dart';
import 'package:vishing_app/utils/phone_format.dart';

void main() {
  test('same results as the backend', () {
    const cases = {
      '012-345 6789': '+60123456789',
      '+60 12 345 6789': '+60123456789',
      '60123456789': '+60123456789',
      '0060123456789': '+60123456789',
      '+6531234567': '+6531234567',
    };
    cases.forEach((raw, want) => expect(normalizePhone(raw), want));
    for (final bad in ['12', 'abc', '']) {
      expect(normalizePhone(bad), isNull);
    }
  });
}
