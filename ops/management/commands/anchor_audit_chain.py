import json
import logging
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from audit.models import AuditEntry, verify_chain

log = logging.getLogger("ops.audit")


class Command(BaseCommand):
    help = ("Verify the audit chain, then send its latest entry number and hash to AUDIT_ANCHOR_WEBHOOK, "
            "so a copy exists off this server. Anyone holding an old anchor can later prove history was not rewritten.")

    def handle(self, *args, **opts):
        ok, bad = verify_chain()
        if not ok:
            log.error("AUDIT CHAIN BROKEN at entry #%s", bad)
            raise CommandError(f"Audit chain broken at entry #{bad}; not anchoring.")
        head = AuditEntry.objects.order_by("-seq").first()
        anchor = {
            "service": settings.AUTHORITY_NAME,
            "seq": head.seq if head else 0,
            "hash": head.hash if head else "0" * 64,
            "at": timezone.now().isoformat(),
        }
        log.info("Audit anchor %s", json.dumps(anchor))
        self.stdout.write(json.dumps(anchor))
        url = settings.AUDIT_ANCHOR_WEBHOOK
        if not url:
            log.warning("AUDIT_ANCHOR_WEBHOOK not set; anchor only written to the log.")
            return
        req = urllib.request.Request(url, data=json.dumps(anchor).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status >= 300:
                    raise CommandError(f"Anchor webhook answered {resp.status}")
        except OSError as e:
            log.error("Could not deliver audit anchor: %s", e)
            raise CommandError(f"Could not deliver audit anchor: {e}") from e
