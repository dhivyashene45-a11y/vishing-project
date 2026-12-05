/// Phone numbers in E.164 format (+60...). Same rules as backend/app/services/phone_numbers.py.
String? normalizePhone(String raw, {String defaultCountry = '60'}) {
  var s = raw.replaceAll(RegExp(r'[\s\-().]'), '');
  if (s.startsWith('00')) {
    s = '+${s.substring(2)}';
  } else if (s.startsWith('0')) {
    s = '+$defaultCountry${s.substring(1)}';
  } else if (s.startsWith(defaultCountry) && !s.startsWith('+')) {
    s = '+$s';
  }
  return RegExp(r'^\+[1-9][0-9]{7,14}$').hasMatch(s) ? s : null;
}
