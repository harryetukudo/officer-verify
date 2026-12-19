from django.core.management.base import BaseCommand

from public.sms import send_pending


class Command(BaseCommand):
    help = "Retry SMS replies that could not be sent yet (the scheduler runs this every minute)."

    def handle(self, *args, **opts):
        n = send_pending()
        if n:
            self.stdout.write(f"Tried {n} queued SMS.")
