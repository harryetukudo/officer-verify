import 'package:material_ui/material_ui.dart';

import 'scope.dart';
import 'screens/my_reports_screen.dart';
import 'screens/report_screen.dart';
import 'screens/verify_screen.dart';
import 'theme.dart';

class OfficerVerifyApp extends StatelessWidget {
  const OfficerVerifyApp({super.key});

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'Officer check',
        theme: buildTheme(),
        debugShowCheckedModeBanner: false,
        home: const HomeShell(),
      );
}

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _tab = 0;
  int _reportFormVersion = 0; // bumping it gives a fresh report form
  String _prefillNumber = '';
  String? _prefillCategory;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => AppScope.of(context).refreshInfo());
  }

  void _startReport(String serviceNumber) => setState(() {
        _prefillNumber = serviceNumber;
        _prefillCategory = 'impersonation';
        _reportFormVersion++;
        _tab = 1;
      });

  void _selectTab(int i) => setState(() {
        if (i == 1 && _tab == 1) {
          _reportFormVersion++; // tapping Report again starts a new report
          _prefillNumber = '';
          _prefillCategory = null;
        }
        _tab = i;
      });

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    return ValueListenableBuilder(
      valueListenable: scope.info,
      builder: (context, info, _) => Scaffold(
        appBar: AppBar(
          title: Text(info.authorityName, overflow: TextOverflow.ellipsis),
          bottom: info.isPrototype
              ? const PreferredSize(
                  preferredSize: Size.fromHeight(26),
                  child: ColoredBox(
                    color: AppColors.warnBg,
                    child: SizedBox(
                      width: double.infinity,
                      height: 26,
                      child: Center(
                        child: Text('Prototype with fictional data. Not an official service.',
                            style: TextStyle(color: AppColors.warn, fontSize: 12, fontWeight: FontWeight.w600)),
                      ),
                    ),
                  ),
                )
              : null,
        ),
        body: SafeArea(
          child: IndexedStack(index: _tab, children: [
            VerifyScreen(onReport: _startReport),
            ReportScreen(
              key: ValueKey(_reportFormVersion),
              initialServiceNumber: _prefillNumber,
              initialCategory: _prefillCategory,
              onSaved: () => setState(() {}),
            ),
            MyReportsScreen(key: ValueKey('reports-$_tab')),
          ]),
        ),
        bottomNavigationBar: NavigationBar(
          selectedIndex: _tab,
          onDestinationSelected: _selectTab,
          destinations: const [
            NavigationDestination(icon: Icon(Icons.verified_user_outlined), selectedIcon: Icon(Icons.verified_user), label: 'Check officer'),
            NavigationDestination(icon: Icon(Icons.flag_outlined), selectedIcon: Icon(Icons.flag), label: 'Report'),
            NavigationDestination(icon: Icon(Icons.receipt_long_outlined), selectedIcon: Icon(Icons.receipt_long), label: 'My reports'),
          ],
        ),
      ),
    );
  }
}
