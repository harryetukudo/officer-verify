import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../api.dart';
import '../models.dart';
import '../scope.dart';
import '../storage.dart';
import '../theme.dart';

class ReportScreen extends StatefulWidget {
  const ReportScreen({super.key, this.initialServiceNumber = '', this.initialCategory, required this.onSaved});

  final String initialServiceNumber;
  final String? initialCategory;
  final VoidCallback onSaved;

  @override
  State<ReportScreen> createState() => _ReportScreenState();
}

class _ReportScreenState extends State<ReportScreen> {
  final _form = GlobalKey<FormState>();
  late final _serviceNumber = TextEditingController(text: widget.initialServiceNumber);
  final _description = TextEditingController();
  final _location = TextEditingController();
  final _name = TextEditingController();
  final _phone = TextEditingController();
  late String? _category = widget.initialCategory;
  bool _anonymous = true, _busy = false;
  String? _error, _reference;
  Map<String, List<String>> _fieldErrors = const {};

  @override
  void dispose() {
    for (final c in [_serviceNumber, _description, _location, _name, _phone]) {
      c.dispose();
    }
    super.dispose();
  }

  String? _serverError(String field) => _fieldErrors[field]?.join(' ');

  Future<void> _submit() async {
    setState(() {
      _error = null;
      _fieldErrors = const {};
    });
    if (!_form.currentState!.validate()) return;
    final scope = AppScope.of(context);
    final categories = scope.info.value.reportCategories;
    setState(() => _busy = true);
    try {
      final ref = await scope.api.submitReport(NewReport(
        category: _category!,
        description: _description.text.trim(),
        serviceNumber: _serviceNumber.text.trim(),
        location: _location.text.trim(),
        anonymous: _anonymous,
        contactName: _name.text.trim(),
        contactPhone: _phone.text.trim(),
      ));
      await scope.store.addReport(SavedReport(
        reference: ref,
        categoryLabel: categories.firstWhere((c) => c.value == _category, orElse: () => (value: '', label: 'Report')).label,
        createdAt: DateTime.now(),
      ));
      widget.onSaved();
      setState(() => _reference = ref);
    } on OfflineException {
      setState(() => _error = "Can't reach the service. Check your connection and try again, "
          'or dial ${scope.info.value.ussdCode} to report without data.');
    } on ApiException catch (e) {
      setState(() {
        _error = e.message;
        _fieldErrors = e.fieldErrors;
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_reference != null) return _Receipt(reference: _reference!);
    final categories = AppScope.of(context).info.value.reportCategories;
    return Form(
      key: _form,
      child: ListView(padding: const EdgeInsets.all(16), children: [
        Semantics(
          header: true,
          child: Text('Report a problem',
              style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.bold)),
        ),
        const SizedBox(height: 4),
        const Text('You will get a reference number to check progress. You can stay anonymous.',
            style: TextStyle(color: AppColors.muted)),
        const SizedBox(height: 16),
        DropdownButtonFormField<String>(
          key: const Key('category'),
          initialValue: _category,
          isExpanded: true,
          decoration: InputDecoration(labelText: 'What happened?', errorText: _serverError('category')),
          items: [for (final c in categories) DropdownMenuItem(value: c.value, child: Text(c.label))],
          onChanged: (v) => setState(() => _category = v),
          validator: (v) => v == null ? 'Choose one' : null,
        ),
        const SizedBox(height: 12),
        TextFormField(
          key: const Key('description'),
          controller: _description,
          minLines: 4,
          maxLines: 8,
          maxLength: 4000,
          decoration: InputDecoration(
            labelText: 'Describe what happened',
            alignLabelWithHint: true,
            errorText: _serverError('description'),
          ),
          validator: (v) => (v == null || v.trim().isEmpty) ? 'Tell us briefly what happened' : null,
        ),
        TextFormField(
          controller: _location,
          decoration: InputDecoration(labelText: 'Where? (optional)', errorText: _serverError('location')),
        ),
        const SizedBox(height: 12),
        TextFormField(
          controller: _serviceNumber,
          textCapitalization: TextCapitalization.characters,
          decoration: InputDecoration(
            labelText: 'Service number they gave (optional)',
            errorText: _serverError('service_number'),
          ),
        ),
        const SizedBox(height: 8),
        SwitchListTile(
          key: const Key('anonymous'),
          contentPadding: EdgeInsets.zero,
          value: _anonymous,
          onChanged: (v) => setState(() => _anonymous = v),
          title: const Text('Keep me anonymous'),
          subtitle: Text(_anonymous
              ? 'Your name and phone number are not sent.'
              : 'Police may contact you about this report.'),
        ),
        if (!_anonymous) ...[
          TextFormField(controller: _name, decoration: const InputDecoration(labelText: 'Your name (optional)')),
          const SizedBox(height: 12),
          TextFormField(
            key: const Key('phone'),
            controller: _phone,
            keyboardType: TextInputType.phone,
            decoration: InputDecoration(labelText: 'Your phone number', errorText: _serverError('contact_phone')),
            validator: (v) => (!_anonymous && (v == null || v.trim().isEmpty))
                ? 'Give a phone number, or switch on "Keep me anonymous"'
                : null,
          ),
        ],
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, style: const TextStyle(color: AppColors.bad, fontWeight: FontWeight.w600)),
        ],
        const SizedBox(height: 16),
        FilledButton(
          key: const Key('submit'),
          onPressed: _busy ? null : _submit,
          child: _busy
              ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
              : const Text('Send report'),
        ),
      ]),
    );
  }
}

class _Receipt extends StatelessWidget {
  const _Receipt({required this.reference});
  final String reference;

  @override
  Widget build(BuildContext context) => ListView(padding: const EdgeInsets.all(16), children: [
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: AppColors.okBg,
            border: Border.all(color: AppColors.ok, width: 2),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Column(children: [
            const Icon(Icons.check_circle, color: AppColors.ok, size: 48),
            const SizedBox(height: 8),
            Text('Report received', style: Theme.of(context).textTheme.titleLarge?.copyWith(fontWeight: FontWeight.bold)),
            const SizedBox(height: 12),
            const Text('Your reference number is'),
            SelectableText(reference,
                key: const Key('reference'),
                style: const TextStyle(fontSize: 30, fontWeight: FontWeight.bold, letterSpacing: 1.5)),
            const SizedBox(height: 8),
            TextButton.icon(
              onPressed: () {
                Clipboard.setData(ClipboardData(text: reference));
                ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Reference copied')));
              },
              icon: const Icon(Icons.copy),
              label: const Text('Copy'),
            ),
            const SizedBox(height: 8),
            const Text(
              'It is saved under My reports on this phone. Write it down too, so you can check progress by SMS or USSD.',
              textAlign: TextAlign.center,
            ),
          ]),
        ),
      ]);
}
