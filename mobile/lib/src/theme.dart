import 'package:material_ui/material_ui.dart';

class AppColors {
  static const ink = Color(0xFF1B2430);
  static const ok = Color(0xFF14663A);
  static const okBg = Color(0xFFE6F4EC);
  static const warn = Color(0xFF7A4B00);
  static const warnBg = Color(0xFFFFF4E0);
  static const bad = Color(0xFF9B1C1C);
  static const badBg = Color(0xFFFDECEC);
  static const muted = Color(0xFF5B6675);
}

ThemeData buildTheme() {
  final scheme = ColorScheme.fromSeed(seedColor: AppColors.ink, primary: AppColors.ink, surface: Colors.white);
  return ThemeData(
    colorScheme: scheme,
    scaffoldBackgroundColor: const Color(0xFFF6F7F9),
    appBarTheme: const AppBarTheme(backgroundColor: AppColors.ink, foregroundColor: Colors.white),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder(), filled: true, fillColor: Colors.white),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52), textStyle: const TextStyle(fontSize: 17)),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52), textStyle: const TextStyle(fontSize: 16)),
    ),
  );
}
