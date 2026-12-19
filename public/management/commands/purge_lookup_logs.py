from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from public.models import LookupLog, OutboundSms


class Command(BaseCommand):
    help = "Delete lookup logs and SMS records older than LOOKUP_LOG_RETENTION_DAYS (run daily)."

    def handle(self, *args, **opts):
        cutoff = timezone.now() - timedelta(days=settings.LOOKUP_LOG_RETENTION_DAYS)
        n, _ = LookupLog.objects.filter(created_at__lt=cutoff).delete()
        m, _ = OutboundSms.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(f"Deleted {n} lookup log rows and {m} SMS records older than {cutoff:%Y-%m-%d}.")
