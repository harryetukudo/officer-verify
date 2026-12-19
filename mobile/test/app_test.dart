import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:officer_verify/src/api.dart';
import 'package:officer_verify/src/app.dart';
import 'package:officer_verify/src/config.dart';
import 'package:officer_verify/src/scope.dart';
import 'package:officer_verify/src/storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'fake_server.dart';

class Harness {
  final server = FakeServer();
  final launched = <Uri>[];
  String? nextScan;
  late LocalStore store;

  Future<void> pump(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 2400);
    tester.view.devicePixelRatio = 2.5;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    store = await LocalStore.open();
    const config = AppConfig(apiBaseUrl: 'https://verify.test');
    await tester.pumpWidget(AppScope(
      config: config,
      api: ApiClient(config.apiBase, client: server.client),
      store: store,
      scanQr: (_) async => nextScan,
      launch: (uri) async {
        launched.add(uri);
        return true;
      },
      child: const OfficerVerifyApp(),
    ));
    await tester.pumpAndSettle();
  }
}

Future<void> check(WidgetTester tester, String number) async {
  await tester.enterText(find.byKey(const Key('serviceNumber')), number);
  await tester.tap(find.byKey(const Key('check')));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('loads service details and shows the prototype banner', (tester) async {
    final h = Harness();
    await h.pump(tester);
    expect(find.text('State Police Command (pilot)'), findsOneWidget);
    expect(find.textContaining('Prototype with fictional data'), findsOneWidget);
    expect(h.store.info?.controlRoomPhone, '0700-000-0000'); // saved for offline use
  });

  testWidgets('the number field is announced with its own label', (tester) async {
    final h = Harness();
    await h.pump(tester);
    final handle = tester.ensureSemantics();
    expect(tester.getSemantics(find.byKey(const Key('serviceNumber'))).label, 'Service number');
    expect(find.bySemanticsLabel('Is this a real police officer?'), findsOneWidget);
    handle.dispose();
  });

  testWidgets('verified officer: details and a working call button', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await check(tester, 'dm10001');
    expect(find.text('Registered officer'), findsOneWidget);
    expect(find.text('Ada Example'), findsOneWidget);
    expect(find.text('Valid until 2027-12-17'), findsOneWidget);
    await tester.tap(find.text('Call station 0700-000-0001'));
    expect(h.launched.last, Uri(scheme: 'tel', path: '0700-000-0001'));
  });

  testWidgets('suspended officer is a warning, with Report this', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await check(tester, 'DM10003');
    expect(find.text('Officer is suspended'), findsOneWidget);
    expect(find.textContaining('NOT on active duty'), findsOneWidget);
    expect(find.text('Report this'), findsOneWidget);
  });

  testWidgets('active officer with an invalid card is a warning, not a tick', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await check(tester, 'DM10008');
    expect(find.text('ID card not valid'), findsOneWidget);
    expect(find.text('Registered officer'), findsNothing);
    expect(find.textContaining('Do not rely on the card'), findsOneWidget);
    expect(find.byIcon(Icons.verified), findsNothing);
  });

  testWidgets('unconfirmed: warning, control room, and Report this opens a prefilled report', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await check(tester, 'ZZ999');
    expect(find.text('Not confirmed'), findsOneWidget);
    await tester.tap(find.text('Call control room 0700-000-0000'));
    expect(h.launched.last.scheme, 'tel');
    await tester.tap(find.text('Report this'));
    await tester.pumpAndSettle();
    expect(find.text('Report a problem'), findsOneWidget);
    expect(find.text('Someone pretending to be police'), findsOneWidget);
  });

  testWidgets('empty number asks for one without calling the server', (tester) async {
    final h = Harness();
    await h.pump(tester);
    final before = h.server.requests.length;
    await tester.tap(find.byKey(const Key('check')));
    await tester.pump();
    expect(find.textContaining('Type the service number'), findsOneWidget);
    expect(h.server.requests.length, before);
  });

  testWidgets('rate limited', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await check(tester, 'BUSY');
    expect(find.text('Please wait'), findsOneWidget);
  });

  testWidgets('offline: shows USSD, SMS and call options that work', (tester) async {
    final h = Harness();
    await h.pump(tester);
    h.server.offline = true;
    await check(tester, 'DM10001');
    expect(find.text("Can't reach the service"), findsOneWidget);
    await tester.tap(find.text('Dial *000#'));
    expect(h.launched.last.toString(), 'tel:*000%23');
    await tester.tap(find.text('Text VERIFY DM10001 to 00000'));
    expect(h.launched.last.scheme, 'sms');
    expect(h.launched.last.queryParameters['body'], 'VERIFY DM10001');
  });

  testWidgets('scanning an official QR code checks it with the API', (tester) async {
    final h = Harness()..nextScan = 'https://verify.test/v/good-token';
    await h.pump(tester);
    await tester.tap(find.byKey(const Key('scan')));
    await tester.pumpAndSettle();
    expect(find.text('Registered officer (genuine QR)'), findsOneWidget);
    expect(h.server.requests.last.url.path, '/api/v1/qr/good-token');
  });

  testWidgets('a QR code from another site is called out as fake, and never fetched', (tester) async {
    final h = Harness()..nextScan = 'https://verify-test.com/v/good-token';
    await h.pump(tester);
    final before = h.server.requests.length;
    await tester.tap(find.byKey(const Key('scan')));
    await tester.pumpAndSettle();
    expect(find.text('Not an official QR code'), findsOneWidget);
    expect(h.server.requests.length, before);
  });

  testWidgets('cancelling the scanner changes nothing', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await tester.tap(find.byKey(const Key('scan')));
    await tester.pumpAndSettle();
    expect(find.text('Is this a real police officer?'), findsOneWidget);
    expect(find.text('Not confirmed'), findsNothing);
  });

  Future<void> openReport(WidgetTester tester) async {
    await tester.tap(find.text('Report').last);
    await tester.pumpAndSettle();
  }

  Future<void> fillReport(WidgetTester tester) async {
    await tester.tap(find.byKey(const Key('category')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Extortion or bribe demand').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('description')), 'Asked for money at a roadblock');
  }

  Future<void> submit(WidgetTester tester) async {
    await tester.ensureVisible(find.byKey(const Key('submit')));
    await tester.tap(find.byKey(const Key('submit')));
    await tester.pumpAndSettle();
  }

  testWidgets('report form validates before sending', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await openReport(tester);
    await submit(tester);
    expect(find.text('Choose one'), findsOneWidget);
    expect(find.text('Tell us briefly what happened'), findsOneWidget);
    expect(h.server.reports, isEmpty);
  });

  testWidgets('named report needs a phone number', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await openReport(tester);
    await fillReport(tester);
    await tester.tap(find.byKey(const Key('anonymous')));
    await tester.pumpAndSettle();
    await submit(tester);
    expect(find.textContaining('Give a phone number'), findsOneWidget);
    expect(h.server.reports, isEmpty);
  });

  testWidgets('anonymous report: reference shown, saved, and status can be checked', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await openReport(tester);
    await fillReport(tester);
    await submit(tester);
    expect(find.text('RPT-TEST2345'), findsOneWidget);
    expect(h.server.reports['RPT-TEST2345']!['anonymous'], isTrue);
    expect(h.store.reports.single.reference, 'RPT-TEST2345');

    await tester.tap(find.text('My reports').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('RPT-TEST2345'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Under review'), findsOneWidget);
  });

  testWidgets('checking an unknown reference says so', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await tester.tap(find.text('My reports').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('reference')), 'rpt-nope0000');
    await tester.pump();
    await tester.tap(find.text('Check'));
    await tester.pumpAndSettle();
    expect(find.text('No report found with reference RPT-NOPE0000.'), findsOneWidget);
  });

  testWidgets('offline report send suggests USSD', (tester) async {
    final h = Harness();
    await h.pump(tester);
    await openReport(tester);
    await fillReport(tester);
    h.server.offline = true;
    await submit(tester);
    expect(find.textContaining('dial *000#'), findsOneWidget);
  });
}
