import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import 'models.dart';

/// The phone could not reach the service (no data, no signal, server down).
class OfflineException implements Exception {
  const OfflineException();
}

/// The service answered, but not with something the app understands.
class ApiException implements Exception {
  const ApiException(this.message, {this.fieldErrors = const {}});
  final String message;
  final Map<String, List<String>> fieldErrors;
  @override
  String toString() => message;
}

class ApiClient {
  ApiClient(this.base, {http.Client? client, this.timeout = const Duration(seconds: 15)})
      : _http = client ?? http.Client();

  final Uri base;
  final http.Client _http;
  final Duration timeout;

  Uri _u(String path, [Map<String, String>? query]) =>
      base.replace(path: '${base.path.replaceAll(RegExp(r'/$'), '')}$path', queryParameters: query);

  Future<http.Response> _send(Future<http.Response> Function() call) async {
    try {
      return await call().timeout(timeout);
    } on TimeoutException {
      throw const OfflineException();
    } on http.ClientException {
      throw const OfflineException();
    }
  }

  Map<String, dynamic> _json(http.Response r) {
    try {
      return jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
    } on FormatException {
      throw ApiException('Unexpected reply from the service (${r.statusCode}).');
    }
  }

  Future<PlatformInfo> info() async {
    final r = await _send(() => _http.get(_u('/api/v1/info')));
    if (r.statusCode != 200) throw ApiException('Could not load service details (${r.statusCode}).');
    return PlatformInfo.fromJson(_json(r));
  }

  Future<VerifyResult> verifyServiceNumber(String serviceNumber) async {
    final r = await _send(() => _http.get(_u('/api/v1/verify', {'service_number': serviceNumber.trim()})));
    if (r.statusCode != 200) throw ApiException('The check failed (${r.statusCode}). Try again.');
    return VerifyResult.fromJson(_json(r));
  }

  Future<VerifyResult> verifyQrToken(String token) async {
    final r = await _send(() => _http.get(_u('/api/v1/qr/${Uri.encodeComponent(token)}')));
    if (r.statusCode != 200) throw ApiException('The check failed (${r.statusCode}). Try again.');
    return VerifyResult.fromJson(_json(r));
  }

  Future<String> submitReport(NewReport report) async {
    final r = await _send(() => _http.post(_u('/api/v1/reports'),
        headers: {'Content-Type': 'application/json'}, body: jsonEncode(report.toJson())));
    final body = _json(r);
    if (r.statusCode == 201) return body['reference'] as String;
    if (r.statusCode == 429) throw ApiException(body['message'] as String? ?? 'Too many reports. Try later.');
    final errors = <String, List<String>>{
      for (final e in (body['errors'] as Map<String, dynamic>? ?? const {}).entries)
        e.key: [for (final m in e.value as List) m.toString()],
    };
    throw ApiException('Please check the form.', fieldErrors: errors);
  }

  /// Returns null if no report has that reference.
  Future<ReportStatus?> reportStatus(String reference) async {
    final r = await _send(() => _http.get(_u('/api/v1/reports/${Uri.encodeComponent(reference.trim().toUpperCase())}')));
    if (r.statusCode == 404) return null;
    if (r.statusCode != 200) throw ApiException('Could not check the report (${r.statusCode}).');
    return ReportStatus.fromJson(_json(r));
  }
}
