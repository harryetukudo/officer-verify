import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// A stand-in for the Django API, with the same response shapes.
class FakeServer {
  final requests = <http.Request>[];
  bool offline = false;
  final reports = <String, Map<String, dynamic>>{};

  static const info = {
    'authority_name': 'State Police Command (pilot)',
    'control_room_phone': '0700-000-0000',
    'ussd_code': '*000#',
    'sms_number': '00000',
    'public_base_url': 'https://verify.test',
    'is_prototype': true,
    'report_categories': [
      {'value': 'impersonation', 'label': 'Someone pretending to be police'},
      {'value': 'extortion', 'label': 'Extortion or bribe demand'},
      {'value': 'other', 'label': 'Other'},
    ],
  };

  static Map<String, dynamic> officer(String sn, {String status = 'active', bool cardValid = true}) => {
        'result': 'confirmed',
        'name': 'Ada Example',
        'service_number': sn,
        'rank': 'Inspector',
        'station': 'Demo Central Station',
        'division': 'Demo Division 1',
        'station_phone': '0700-000-0001',
        'status': status,
        'status_label': status == 'active' ? 'Active' : 'Suspended',
        'card_valid': cardValid,
        'card_expires': '2027-12-17',
      };

  static const unconfirmed = {
    'result': 'unconfirmed',
    'message': 'We cannot confirm this officer. Do not hand over money or documents.',
    'control_room_phone': '0700-000-0000',
  };

  late final client = MockClient((req) async {
    requests.add(req);
    if (offline) throw http.ClientException('no network');
    final path = req.url.path;
    if (path == '/api/v1/info') return _json(info);
    if (path == '/api/v1/verify') {
      final sn = req.url.queryParameters['service_number']!.toUpperCase();
      return _json(switch (sn) {
        'DM10001' => officer('DM10001'),
        'DM10003' => officer('DM10003', status: 'suspended', cardValid: false),
        'DM10008' => officer('DM10008', cardValid: false),
        'BUSY' => {'result': 'rate_limited', 'message': 'Too many checks. Please wait a few minutes and try again.'},
        _ => unconfirmed,
      });
    }
    if (path.startsWith('/api/v1/qr/')) {
      return _json(path.endsWith('/good-token') ? officer('DM10001') : unconfirmed);
    }
    if (path == '/api/v1/reports' && req.method == 'POST') {
      final body = jsonDecode(req.body) as Map<String, dynamic>;
      if (body['anonymous'] == false && (body['contact_phone'] ?? '') == '') {
        return _json({
          'errors': {'contact_phone': ['Give a phone number']},
        }, 400);
      }
      const ref = 'RPT-TEST2345';
      reports[ref] = body;
      return _json({'reference': ref, 'status': 'received'}, 201);
    }
    if (path.startsWith('/api/v1/reports/')) {
      final ref = path.split('/').last;
      if (ref == 'RPT-TEST2345' || ref == 'RPT-KNOWN234') {
        return _json({'reference': ref, 'status': 'under_review', 'status_label': 'Under review', 'update': ''});
      }
      return _json({'error': 'Not found'}, 404);
    }
    return http.Response('not found', 404);
  });

  static http.Response _json(Object body, [int status = 200]) =>
      http.Response(jsonEncode(body), status, headers: {'content-type': 'application/json'});
}
