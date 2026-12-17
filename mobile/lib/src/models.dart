/// Data returned by the platform's public API.
library;

sealed class VerifyResult {
  const VerifyResult();

  factory VerifyResult.fromJson(Map<String, dynamic> j) => switch (j['result']) {
        'confirmed' => Confirmed.fromJson(j),
        'rate_limited' => RateLimited(j['message'] as String? ?? 'Too many checks. Please wait and try again.'),
        _ => Unconfirmed(
            message: j['message'] as String? ?? 'We cannot confirm this officer.',
            controlRoomPhone: j['control_room_phone'] as String? ?? '',
          ),
      };
}

class Confirmed extends VerifyResult {
  const Confirmed({
    required this.name,
    required this.serviceNumber,
    required this.rank,
    required this.station,
    required this.division,
    required this.stationPhone,
    required this.status,
    required this.statusLabel,
    required this.cardValid,
    this.cardExpires,
    this.photoUrl,
  });

  factory Confirmed.fromJson(Map<String, dynamic> j) => Confirmed(
        name: j['name'] as String,
        serviceNumber: j['service_number'] as String,
        rank: j['rank'] as String,
        station: j['station'] as String,
        division: j['division'] as String? ?? '',
        stationPhone: j['station_phone'] as String,
        status: j['status'] as String,
        statusLabel: j['status_label'] as String? ?? j['status'] as String,
        cardValid: j['card_valid'] as bool? ?? false,
        cardExpires: j['card_expires'] as String?,
        photoUrl: j['photo'] as String?,
      );

  final String name, serviceNumber, rank, station, division, stationPhone, status, statusLabel;
  final bool cardValid;
  final String? cardExpires, photoUrl;

  bool get isActive => status == 'active';
}

class Unconfirmed extends VerifyResult {
  const Unconfirmed({required this.message, required this.controlRoomPhone, this.fakeQr = false});
  final String message;
  final String controlRoomPhone;

  /// The QR code did not come from the official service at all.
  final bool fakeQr;
}

class RateLimited extends VerifyResult {
  const RateLimited(this.message);
  final String message;
}

class PlatformInfo {
  const PlatformInfo({
    required this.authorityName,
    required this.controlRoomPhone,
    required this.ussdCode,
    required this.smsNumber,
    required this.isPrototype,
    required this.reportCategories,
  });

  factory PlatformInfo.fromJson(Map<String, dynamic> j) => PlatformInfo(
        authorityName: j['authority_name'] as String? ?? 'Police officer check',
        controlRoomPhone: j['control_room_phone'] as String? ?? '',
        ussdCode: j['ussd_code'] as String? ?? '',
        smsNumber: j['sms_number'] as String? ?? '',
        isPrototype: j['is_prototype'] as bool? ?? false,
        reportCategories: [
          for (final c in (j['report_categories'] as List? ?? const []))
            (value: c['value'] as String, label: c['label'] as String),
        ],
      );

  Map<String, dynamic> toJson() => {
        'authority_name': authorityName,
        'control_room_phone': controlRoomPhone,
        'ussd_code': ussdCode,
        'sms_number': smsNumber,
        'is_prototype': isPrototype,
        'report_categories': [
          for (final c in reportCategories) {'value': c.value, 'label': c.label},
        ],
      };

  final String authorityName, controlRoomPhone, ussdCode, smsNumber;
  final bool isPrototype;
  final List<({String value, String label})> reportCategories;

  static const defaultCategories = [
    (value: 'impersonation', label: 'Someone pretending to be police'),
    (value: 'misconduct', label: 'Misconduct by an officer'),
    (value: 'extortion', label: 'Extortion or bribe demand'),
    (value: 'commendation', label: 'Commendation'),
    (value: 'other', label: 'Other'),
  ];
}

class NewReport {
  const NewReport({
    required this.category,
    required this.description,
    this.serviceNumber = '',
    this.location = '',
    this.anonymous = true,
    this.contactName = '',
    this.contactPhone = '',
  });

  final String category, description, serviceNumber, location, contactName, contactPhone;
  final bool anonymous;

  Map<String, dynamic> toJson() => {
        'category': category,
        'description': description,
        'service_number': serviceNumber,
        'location': location,
        'anonymous': anonymous,
        if (!anonymous) 'contact_name': contactName,
        if (!anonymous) 'contact_phone': contactPhone,
      };
}

class ReportStatus {
  const ReportStatus({required this.reference, required this.status, required this.statusLabel, this.update = ''});

  factory ReportStatus.fromJson(Map<String, dynamic> j) => ReportStatus(
        reference: j['reference'] as String,
        status: j['status'] as String,
        statusLabel: j['status_label'] as String? ?? j['status'] as String,
        update: j['update'] as String? ?? '',
      );

  final String reference, status, statusLabel, update;
}
