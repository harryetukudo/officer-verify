import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../models.dart';
import '../qr.dart';
import '../scope.dart';
import '../theme.dart';
import '../widgets/offline_help.dart';
import '../widgets/result_card.dart';

class VerifyScreen extends StatefulWidget {
  const VerifyScreen({super.key, required this.onReport});
  final void Function(String serviceNumber) onReport;

  @override
  State<VerifyScreen> createState() => _VerifyScreenState();
}

class _VerifyScreenState extends State<VerifyScreen> {
  final _number = TextEditingController();
  final _scroll = ScrollController();
  VerifyResult? _result;
  bool _viaQr = false, _busy = false, _offline = false;
  String? _error;

  @override
  void dispose() {
    _number.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _run(Future<VerifyResult> Function() check, {required bool viaQr}) async {
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _error = null;
      _offline = false;
    });
    try {
      final r = await check();
      if (!mounted) return;
      setState(() {
        _result = r;
        _viaQr = viaQr;
      });
      _scroll.animateTo(0, duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
    } on OfflineException {
      setState(() {
        _result = null;
        _offline = true;
      });
    } on ApiException catch (e) {
      setState(() {
        _result = null;
        _error = e.message;
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _checkNumber() {
    final n = _number.text.trim();
    if (n.isEmpty) {
      setState(() => _error = 'Type the service number from their ID card.');
      return;
    }
    final api = AppScope.of(context).api;
    _run(() => api.verifyServiceNumber(n), viaQr: false);
  }

  Future<void> _scan() async {
    final scope = AppScope.of(context);
    final raw = await scope.scanQr(context);
    if (raw == null || !mounted) return;
    switch (parseQr(raw, scope.config.apiBase)) {
      case OfficialQr(:final token):
        _run(() => scope.api.verifyQrToken(token), viaQr: true);
      case ForeignQr():
        setState(() {
          _offline = false;
          _error = null;
          _viaQr = true;
          _result = Unconfirmed(
            fakeQr: true,
            controlRoomPhone: scope.info.value.controlRoomPhone,
            message: 'This QR code does not come from the official officer register. The ID card may be fake. '
                'Do not hand over money or documents.',
          );
        });
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      controller: _scroll,
      padding: const EdgeInsets.all(16),
      children: [
        if (_result != null) ...[
          ResultCard(result: _result!, viaQr: _viaQr, onReport: widget.onReport),
          const SizedBox(height: 16),
        ],
        if (_offline) ...[
          OfflineHelp(prominent: true, serviceNumber: _number.text),
          const SizedBox(height: 16),
        ],
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Semantics(
                header: true,
                container: true,
                child: Text('Is this a real police officer?',
                    style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
              ),
              const SizedBox(height: 6),
              Semantics(
                container: true,
                child: const Text('Scan the QR code on their ID card, or type the service number printed on it.',
                    style: TextStyle(color: AppColors.muted)),
              ),
              const SizedBox(height: 16),
              FilledButton.icon(
                key: const Key('scan'),
                onPressed: _busy ? null : _scan,
                icon: const Icon(Icons.qr_code_scanner),
                label: const Text('Scan ID card QR code'),
              ),
              const SizedBox(height: 16),
              TextField(
                key: const Key('serviceNumber'),
                controller: _number,
                textCapitalization: TextCapitalization.characters,
                autocorrect: false,
                textInputAction: TextInputAction.search,
                onSubmitted: (_) => _checkNumber(),
                decoration: InputDecoration(labelText: 'Service number', errorText: _error),
              ),
              const SizedBox(height: 12),
              OutlinedButton(
                key: const Key('check'),
                onPressed: _busy ? null : _checkNumber,
                child: _busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
                    : const Text('Check number'),
              ),
            ]),
          ),
        ),
        if (!_offline) ...[const SizedBox(height: 16), const OfflineHelp()],
      ],
    );
  }
}
