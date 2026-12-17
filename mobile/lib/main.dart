import 'package:material_ui/material_ui.dart';

import 'src/api.dart';
import 'src/app.dart';
import 'src/config.dart';
import 'src/scope.dart';
import 'src/screens/scan_screen.dart';
import 'src/storage.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final config = AppConfig.fromEnvironment();
  final store = await LocalStore.open();
  runApp(AppScope(
    config: config,
    api: ApiClient(config.apiBase),
    store: store,
    scanQr: ScanScreen.open,
    child: const OfficerVerifyApp(),
  ));
}
