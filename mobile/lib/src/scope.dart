import 'package:flutter/widgets.dart';
import 'package:url_launcher/url_launcher.dart';

import 'api.dart';
import 'config.dart';
import 'models.dart';
import 'storage.dart';

typedef Launcher = Future<bool> Function(Uri uri);
typedef QrScanner = Future<String?> Function(BuildContext context);

/// Shared services, reachable from any widget with AppScope.of(context).
class AppScope extends InheritedWidget {
  AppScope({
    super.key,
    required this.config,
    required this.api,
    required this.store,
    required this.scanQr,
    Launcher? launch,
    required super.child,
  })  : launch = launch ?? ((uri) => launchUrl(uri)),
        info = ValueNotifier(store.info ??
            PlatformInfo(
              authorityName: 'Police officer check',
              controlRoomPhone: config.fallbackControlRoom,
              ussdCode: config.fallbackUssdCode,
              smsNumber: config.fallbackSmsNumber,
              isPrototype: false,
              reportCategories: PlatformInfo.defaultCategories,
            ));

  final AppConfig config;
  final ApiClient api;
  final LocalStore store;
  final QrScanner scanQr;
  final Launcher launch;

  /// Service details: starts from the copy saved on the phone, refreshed from the server.
  final ValueNotifier<PlatformInfo> info;

  static AppScope of(BuildContext context) => context.dependOnInheritedWidgetOfExactType<AppScope>()!;

  Future<void> refreshInfo() async {
    try {
      final fresh = await api.info();
      info.value = fresh;
      await store.saveInfo(fresh);
    } on Object {
      // Offline: keep the saved copy.
    }
  }

  Future<void> call(String number) => launch(Uri(scheme: 'tel', path: number));

  /// '#' must be encoded or the dialler drops everything after it.
  Future<void> dialUssd(String code) => launch(Uri.parse('tel:${code.replaceAll('#', '%23')}'));

  Future<void> sms(String number, String body) => launch(Uri(scheme: 'sms', path: number, queryParameters: {'body': body}));

  @override
  bool updateShouldNotify(AppScope oldWidget) => false;
}
