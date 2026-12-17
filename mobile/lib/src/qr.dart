/// Reads the token from an officer's ID-card QR code.
///
/// Card QR codes hold a link such as `https://verify.example/v/<token>`.
/// The app never opens that link. It only accepts codes whose host is the
/// official service, then asks the official API about the token. A QR code
/// pointing anywhere else is treated as fake.
sealed class QrScan {
  const QrScan();
}

class OfficialQr extends QrScan {
  const OfficialQr(this.token);
  final String token;
}

class ForeignQr extends QrScan {
  const ForeignQr(this.raw);
  final String raw;
}

QrScan parseQr(String raw, Uri officialBase) {
  final uri = Uri.tryParse(raw.trim());
  if (uri == null || !uri.hasScheme || uri.host.isEmpty) return ForeignQr(raw);
  final sameHost = uri.host.toLowerCase() == officialBase.host.toLowerCase();
  final secureEnough = uri.scheme == 'https' || (uri.scheme == 'http' && officialBase.scheme == 'http');
  final segs = uri.pathSegments.where((s) => s.isNotEmpty).toList();
  if (!sameHost || !secureEnough || segs.length != 2 || segs[0] != 'v' || segs[1].isEmpty) {
    return ForeignQr(raw);
  }
  return OfficialQr(segs[1]);
}
