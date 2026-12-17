import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'models.dart';

/// What the app keeps on the phone: the last service details (for offline use)
/// and the reference numbers of reports made from this phone.
/// It never stores who was looked up.
class LocalStore {
  LocalStore(this._prefs);

  static Future<LocalStore> open() async => LocalStore(await SharedPreferences.getInstance());

  final SharedPreferences _prefs;
  static const _infoKey = 'platform_info';
  static const _reportsKey = 'my_reports';

  PlatformInfo? get info {
    final raw = _prefs.getString(_infoKey);
    if (raw == null) return null;
    try {
      return PlatformInfo.fromJson(jsonDecode(raw) as Map<String, dynamic>);
    } on Object {
      return null;
    }
  }

  Future<void> saveInfo(PlatformInfo info) => _prefs.setString(_infoKey, jsonEncode(info.toJson()));

  List<SavedReport> get reports {
    final raw = _prefs.getStringList(_reportsKey) ?? const [];
    return [for (final r in raw) ?SavedReport.tryDecode(r)];
  }

  Future<void> addReport(SavedReport report) async {
    final list = [report, ...reports.where((r) => r.reference != report.reference)];
    await _prefs.setStringList(_reportsKey, [for (final r in list) r.encode()]);
  }

  Future<void> removeReport(String reference) async {
    final list = reports.where((r) => r.reference != reference);
    await _prefs.setStringList(_reportsKey, [for (final r in list) r.encode()]);
  }
}

class SavedReport {
  const SavedReport({required this.reference, required this.categoryLabel, required this.createdAt});

  final String reference, categoryLabel;
  final DateTime createdAt;

  String encode() => jsonEncode({'ref': reference, 'cat': categoryLabel, 'at': createdAt.toIso8601String()});

  static SavedReport? tryDecode(String raw) {
    try {
      final j = jsonDecode(raw) as Map<String, dynamic>;
      return SavedReport(
          reference: j['ref'] as String, categoryLabel: j['cat'] as String, createdAt: DateTime.parse(j['at'] as String));
    } on Object {
      return null;
    }
  }
}
