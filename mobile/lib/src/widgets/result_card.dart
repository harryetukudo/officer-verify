import 'package:material_ui/material_ui.dart';

import '../models.dart';
import '../scope.dart';
import '../theme.dart';

class ResultCard extends StatelessWidget {
  const ResultCard({super.key, required this.result, required this.onReport, this.viaQr = false});

  final VerifyResult result;
  final void Function(String serviceNumber) onReport;
  final bool viaQr;

  @override
  Widget build(BuildContext context) => switch (result) {
        Confirmed r => _ConfirmedCard(r, viaQr: viaQr, onReport: onReport),
        Unconfirmed r => _UnconfirmedCard(r, onReport: onReport),
        RateLimited r => _Box(
            color: AppColors.warn,
            background: AppColors.warnBg,
            icon: Icons.hourglass_top,
            title: 'Please wait',
            children: [Text(r.message)],
          ),
      };
}

class _ConfirmedCard extends StatelessWidget {
  const _ConfirmedCard(this.r, {required this.viaQr, required this.onReport});
  final Confirmed r;
  final bool viaQr;
  final void Function(String) onReport;

  @override
  Widget build(BuildContext context) {
    final good = r.isActive && r.cardValid;
    final scope = AppScope.of(context);
    return _Box(
      color: good ? AppColors.ok : AppColors.warn,
      background: good ? AppColors.okBg : AppColors.warnBg,
      icon: good ? Icons.verified : Icons.warning_amber_rounded,
      title: good
          ? 'Registered officer${viaQr ? ' (genuine QR)' : ''}'
          : r.isActive
              ? 'ID card not valid'
              : 'Officer is ${r.statusLabel.toLowerCase()}',
      children: [
        if (!r.isActive)
          const Padding(
            padding: EdgeInsets.only(bottom: 8),
            child: Text('This person is on the register but is NOT on active duty. They should not act as police.',
                style: TextStyle(fontWeight: FontWeight.w600)),
          ),
        if (r.isActive && !r.cardValid)
          const Padding(
            padding: EdgeInsets.only(bottom: 8),
            child: Text(
                'This person is on the register, but their ID card is not valid. Do not rely on the card. '
                'Call the station line below to check before you hand over money or documents.',
                style: TextStyle(fontWeight: FontWeight.w600)),
          ),
        if (r.photoUrl != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(6),
              child: Image.network(r.photoUrl!, height: 120, semanticLabel: 'Photo of ${r.name}'),
            ),
          ),
        _Row('Name', r.name),
        _Row('Service no.', r.serviceNumber),
        _Row('Rank', r.rank),
        _Row('Station', [r.station, r.division].where((s) => s.isNotEmpty).join(', ')),
        _Row('Status', r.statusLabel),
        _Row('ID card', r.cardValid ? 'Valid until ${r.cardExpires}' : 'Not valid'),
        const SizedBox(height: 8),
        const Text(
          'Check the name and rank match the person in front of you. If in doubt, call the station line below, '
          'not a number the person gives you.',
          style: TextStyle(color: AppColors.muted),
        ),
        const SizedBox(height: 12),
        FilledButton.icon(
          onPressed: () => scope.call(r.stationPhone),
          icon: const Icon(Icons.call),
          label: Text('Call station ${r.stationPhone}'),
        ),
        if (!good) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            onPressed: () => onReport(r.serviceNumber),
            icon: const Icon(Icons.flag_outlined),
            label: const Text('Report this'),
          ),
        ],
      ],
    );
  }
}

class _UnconfirmedCard extends StatelessWidget {
  const _UnconfirmedCard(this.r, {required this.onReport});
  final Unconfirmed r;
  final void Function(String) onReport;

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    final phone = r.controlRoomPhone.isNotEmpty ? r.controlRoomPhone : scope.info.value.controlRoomPhone;
    return _Box(
      color: AppColors.bad,
      background: AppColors.badBg,
      icon: Icons.gpp_bad_outlined,
      title: r.fakeQr ? 'Not an official QR code' : 'Not confirmed',
      children: [
        Text(r.message),
        const SizedBox(height: 12),
        FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: AppColors.bad),
          onPressed: () => scope.call(phone),
          icon: const Icon(Icons.call),
          label: Text('Call control room $phone'),
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(
          onPressed: () => onReport(''),
          icon: const Icon(Icons.flag_outlined),
          label: const Text('Report this'),
        ),
      ],
    );
  }
}

class _Box extends StatelessWidget {
  const _Box({required this.color, required this.background, required this.icon, required this.title, required this.children});
  final Color color, background;
  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Semantics(
        liveRegion: true,
        child: Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: background,
            border: Border.all(color: color, width: 2),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Icon(icon, color: color, size: 28),
              const SizedBox(width: 8),
              Expanded(
                child: Text(title,
                    style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.bold, color: AppColors.ink)),
              ),
            ]),
            const SizedBox(height: 10),
            ...children,
          ]),
        ),
      );
}

class _Row extends StatelessWidget {
  const _Row(this.label, this.value);
  final String label, value;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 96, child: Text(label, style: const TextStyle(color: AppColors.muted))),
          Expanded(child: Text(value, style: const TextStyle(fontWeight: FontWeight.w600))),
        ]),
      );
}
