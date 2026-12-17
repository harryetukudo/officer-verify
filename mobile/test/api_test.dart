import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:officer_verify/src/api.dart';
import 'package:officer_verify/src/models.dart';

import 'fake_server.dart';

void main() {
  late FakeServer server;
  late ApiClient api;

  setUp(() {
    server = FakeServer();
    api = ApiClient(Uri.parse('https://verify.test'), client: server.client);
  });

  test('confirmed lookup is parsed', () async {
    final r = await api.verifyServiceNumber(' DM10001 ');
    expect(r, isA<Confirmed>());
    expect((r as Confirmed).isActive, isTrue);
    expect(server.requests.single.url.queryParameters['service_number'], 'DM10001');
  });

  test('suspended, unconfirmed and rate-limited lookups', () async {
    expect(((await api.verifyServiceNumber('DM10003')) as Confirmed).isActive, isFalse);
    expect(await api.verifyServiceNumber('ZZ1'), isA<Unconfirmed>());
    expect(await api.verifyServiceNumber('BUSY'), isA<RateLimited>());
  });

  test('QR token is URL-encoded into the path', () async {
    await api.verifyQrToken('a/b:c');
    expect(server.requests.single.url.path, '/api/v1/qr/a%2Fb%3Ac');
  });

  test('no network becomes OfflineException', () async {
    server.offline = true;
    expect(() => api.verifyServiceNumber('DM10001'), throwsA(isA<OfflineException>()));
  });

  test('timeout becomes OfflineException', () async {
    final slow = ApiClient(Uri.parse('https://verify.test'),
        timeout: const Duration(milliseconds: 10),
        client: MockClient((_) => Future.delayed(const Duration(seconds: 1), () => http.Response('{}', 200))));
    expect(() => slow.info(), throwsA(isA<OfflineException>()));
  });

  test('anonymous report sends no contact details', () async {
    final ref = await api.submitReport(const NewReport(
        category: 'extortion', description: 'x', contactPhone: '0803', contactName: 'Me'));
    expect(ref, 'RPT-TEST2345');
    expect(server.reports[ref]!.containsKey('contact_phone'), isFalse);
    expect(server.reports[ref]!.containsKey('contact_name'), isFalse);
  });

  test('field errors come back on a 400', () async {
    try {
      await api.submitReport(const NewReport(category: 'other', description: 'x', anonymous: false));
      fail('expected ApiException');
    } on ApiException catch (e) {
      expect(e.fieldErrors['contact_phone'], isNotEmpty);
    }
  });

  test('report status, including unknown references', () async {
    expect((await api.reportStatus('rpt-known234'))!.statusLabel, 'Under review');
    expect(await api.reportStatus('RPT-NOPE0000'), isNull);
  });

  test('info is parsed with categories', () async {
    final info = await api.info();
    expect(info.isPrototype, isTrue);
    expect(info.reportCategories.first.value, 'impersonation');
  });
}
