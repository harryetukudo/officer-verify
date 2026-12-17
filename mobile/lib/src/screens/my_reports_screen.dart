import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../models.dart';
import '../scope.dart';
import '../storage.dart';
import '../theme.dart';

class MyReportsScreen extends StatefulWidget {
  const MyReportsScreen({super.key});

  @override
  State<MyReportsScreen> createState() => _MyReportsScreenState();
}

class _MyReportsScreenState extends State<MyReportsScreen> {
  final _ref = TextEditingController();
  final _statuses = <String, ReportStatus?>{};
  final _loading = <String>{};
  String? _message;

  @override
  void dispose() {
    _ref.dispose();
    super.dispose();
  }

  Future<void> _check(String reference) async {
    final api = AppScope.of(context).api;
    setState(() {
      _loading.add(reference);
      _message = null;
    });
    try {
      final s = await api.reportStatus(reference);
      setState(() {
        _statuses[reference] = s;
        if (s == null) _message = 'No report found with reference $reference.';
      });
    } on OfflineException {
      setState(() => _message = "Can't reach the service. Try again later, or check by SMS: STATUS $reference");
    } on ApiException catch (e) {
      setState(() => _message = e.message);
    } finally {
      if (mounted) setState(() => _loading.remove(reference));
    }
  }

  @override
  Widget build(BuildContext context) {
    final saved = AppScope.of(context).store.reports;
    final typed = _ref.text.trim().toUpperCase();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Semantics(
        header: true,
        child: Text('My reports', style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
      ),
      const SizedBox(height: 4),
      const Text('Reports sent from this phone. Tap one to see its latest status.', style: TextStyle(color: AppColors.muted)),
      const SizedBox(height: 12),
      if (saved.isEmpty)
        const Card(child: Padding(padding: EdgeInsets.all(16), child: Text('No reports sent from this phone yet.'))),
      for (final r in saved)
        Card(
          child: ListTile(
            title: Text(r.reference, style: const TextStyle(fontWeight: FontWeight.bold, letterSpacing: 1)),
            subtitle: Text(_subtitle(r)),
            trailing: _loading.contains(r.reference)
                ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5))
                : const Icon(Icons.refresh),
            onTap: () => _check(r.reference),
          ),
        ),
      const SizedBox(height: 20),
      Semantics(header: true, child: Text('Check another reference', style: Theme.of(context).textTheme.titleMedium)),
      const SizedBox(height: 8),
      TextField(
        key: const Key('reference'),
        controller: _ref,
        textCapitalization: TextCapitalization.characters,
        decoration: const InputDecoration(labelText: 'Reference number', hintText: 'RPT-XXXXXXXX'),
        onChanged: (_) => setState(() {}),
        onSubmitted: (_) => typed.isEmpty ? null : _check(typed),
      ),
      const SizedBox(height: 8),
      OutlinedButton(onPressed: typed.isEmpty ? null : () => _check(typed), child: const Text('Check')),
      if (_statuses[typed] case final s?) ...[
        const SizedBox(height: 8),
        Card(child: ListTile(title: Text(s.reference), subtitle: Text(_statusText(s)))),
      ],
      if (_message != null) ...[
        const SizedBox(height: 12),
        Text(_message!, style: const TextStyle(color: AppColors.bad)),
      ],
    ]);
  }

  String _subtitle(SavedReport r) {
    final date = '${r.createdAt.day}/${r.createdAt.month}/${r.createdAt.year}';
    final s = _statuses[r.reference];
    return s == null ? '${r.categoryLabel} · sent $date' : '${r.categoryLabel} · ${_statusText(s)}';
  }

  String _statusText(ReportStatus s) => s.update.isEmpty ? s.statusLabel : '${s.statusLabel}. ${s.update}';
}
