from django.core.management.base import BaseCommand, CommandError

from audit.models import AuditEntry, verify_chain


class Command(BaseCommand):
    help = "Check that the audit log hash chain is intact."

    def handle(self, *args, **options):
        ok, bad = verify_chain()
        if not ok:
            raise CommandError(f"Audit chain BROKEN at entry #{bad}.")
        self.stdout.write(self.style.SUCCESS(f"Audit chain intact ({AuditEntry.objects.count()} entries)."))
