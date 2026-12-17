/// Build-time settings. Pass with --dart-define, for example:
///   flutter run --dart-define=API_BASE_URL=https://verify.example.gov.ng
class AppConfig {
  const AppConfig({
    required this.apiBaseUrl,
    this.fallbackControlRoom = '0700-000-0000',
    this.fallbackUssdCode = '*000#',
    this.fallbackSmsNumber = '00000',
  });

  factory AppConfig.fromEnvironment() => const AppConfig(
        // 10.0.2.2 is the host machine as seen from the Android emulator.
        apiBaseUrl: String.fromEnvironment('API_BASE_URL', defaultValue: 'http://10.0.2.2:8000'),
        fallbackControlRoom: String.fromEnvironment('CONTROL_ROOM_PHONE', defaultValue: '0700-000-0000'),
        fallbackUssdCode: String.fromEnvironment('USSD_CODE', defaultValue: '*000#'),
        fallbackSmsNumber: String.fromEnvironment('SMS_NUMBER', defaultValue: '00000'),
      );

  final String apiBaseUrl;
  final String fallbackControlRoom;
  final String fallbackUssdCode;
  final String fallbackSmsNumber;

  Uri get apiBase => Uri.parse(apiBaseUrl);
}
