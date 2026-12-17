import 'package:material_ui/material_ui.dart';

import '../scope.dart';
import '../theme.dart';

/// Other ways to check when there is no data: USSD, SMS, or calling the control room.
class OfflineHelp extends StatelessWidget {
  const OfflineHelp({super.key, this.prominent = false, this.serviceNumber = ''});

  final bool prominent;
  final String serviceNumber;

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    return ValueListenableBuilder(
      valueListenable: scope.info,
      builder: (context, info, _) => Card(
        color: prominent ? AppColors.warnBg : null,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(prominent ? "Can't reach the service" : 'No data?',
                style: Theme.of(context).textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Text(prominent
                ? 'Check without internet using one of these. They work on any phone.'
                : 'You can also check without internet:'),
            const SizedBox(height: 8),
            _Action(
              icon: Icons.dialpad,
              label: 'Dial ${info.ussdCode}',
              onTap: () => scope.dialUssd(info.ussdCode),
            ),
            _Action(
              icon: Icons.sms_outlined,
              label: 'Text VERIFY ${serviceNumber.isEmpty ? '<number>' : serviceNumber} to ${info.smsNumber}',
              onTap: () => scope.sms(info.smsNumber, 'VERIFY ${serviceNumber.trim()}'),
            ),
            _Action(
              icon: Icons.call,
              label: 'Call the control room: ${info.controlRoomPhone}',
              onTap: () => scope.call(info.controlRoomPhone),
            ),
          ]),
        ),
      ),
    );
  }
}

class _Action extends StatelessWidget {
  const _Action({required this.icon, required this.label, required this.onTap});
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => ListTile(
        contentPadding: EdgeInsets.zero,
        dense: true,
        leading: Icon(icon, color: AppColors.ink),
        title: Text(label),
        onTap: onTap,
      );
}
