import 'package:flutter_test/flutter_test.dart';
import 'package:officer_verify/src/qr.dart';

void main() {
  final official = Uri.parse('https://verify.example.gov.ng');

  test('accepts an official card link and extracts the token', () {
    final r = parseQr('https://verify.example.gov.ng/v/abc:123.xyz', official);
    expect(r, isA<OfficialQr>());
    expect((r as OfficialQr).token, 'abc:123.xyz');
  });

  test('host match ignores case and surrounding whitespace', () {
    expect(parseQr('  https://VERIFY.example.gov.ng/v/tok \n', official), isA<OfficialQr>());
  });

  test('rejects look-alike and foreign hosts', () {
    for (final raw in [
      'https://verify.example.gov.ng.evil.com/v/tok',
      'https://evil.com/v/tok',
      'https://verify-example-gov.ng/v/tok',
    ]) {
      expect(parseQr(raw, official), isA<ForeignQr>(), reason: raw);
    }
  });

  test('rejects plain http when the service uses https', () {
    expect(parseQr('http://verify.example.gov.ng/v/tok', official), isA<ForeignQr>());
  });

  test('rejects other paths, plain text and empty tokens', () {
    for (final raw in [
      'https://verify.example.gov.ng/',
      'https://verify.example.gov.ng/v/',
      'https://verify.example.gov.ng/staff-admin/v/tok',
      'https://verify.example.gov.ng/v/tok/extra',
      'AB12345',
      'Officer Ada Example, Inspector',
    ]) {
      expect(parseQr(raw, official), isA<ForeignQr>(), reason: raw);
    }
  });

  test('allows http only for a local http development server', () {
    expect(parseQr('http://10.0.2.2:8000/v/tok', Uri.parse('http://10.0.2.2:8000')), isA<OfficialQr>());
  });
}
