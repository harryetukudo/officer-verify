from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from audit.models import record
from public import tokens
from registry.models import Officer, normalise_service_number


class Command(BaseCommand):
    help = "Print the signed QR URL for an officer's ID card (optionally save a PNG with --png)."

    def add_arguments(self, parser):
        parser.add_argument("service_number")
        parser.add_argument("--png", help="Write a QR image here (needs the 'qrcode' package).")

    def handle(self, service_number, png=None, **opts):
        officer = Officer.objects.filter(service_number=normalise_service_number(service_number)).first()
        if officer is None:
            raise CommandError("No such officer.")
        if officer.is_sensitive:
            raise CommandError("Officer is on a sensitive assignment; no public QR is issued.")
        url = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/v/{tokens.issue(officer)}"
        record("system:issue_qr", "qr.issued", officer, {"card_serial": officer.card_serial})
        self.stdout.write(url)
        if png:
            import qrcode
            qrcode.make(url).save(png)
            self.stdout.write(f"Saved {png}")
