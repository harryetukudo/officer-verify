"""Runs the daily maintenance jobs. Started as its own container (see docker-compose.yml)."""
import logging
import signal
import time

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

log = logging.getLogger("ops.scheduler")

DAILY_JOBS = [
    ("purge_lookup_logs", [], {}),
    ("clearsessions", [], {}),
    ("anchor_audit_chain", [], {}),  # verifies the chain first; logs ERROR if it is broken
]


def run_daily_jobs() -> bool:
    all_ok = True
    for name, args, kwargs in DAILY_JOBS:
        started = time.monotonic()
        try:
            call_command(name, *args, **kwargs)
            log.info("job %s ok (%.1fs)", name, time.monotonic() - started)
        except Exception:  # noqa: BLE001  (one failing job must not stop the others)
            all_ok = False
            log.exception("job %s FAILED", name)
    return all_ok


class Command(BaseCommand):
    help = "Run daily maintenance jobs at SCHEDULER_HOUR (in TIME_ZONE). --once runs them now and exits."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, once=False, **opts):
        if once:
            if not run_daily_jobs():
                raise SystemExit(1)
            return
        stop = {"now": False}
        signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
        last_run = None
        log.info("scheduler started; daily jobs at %02d:00 %s", settings.SCHEDULER_HOUR, settings.TIME_ZONE)
        while not stop["now"]:
            now = timezone.localtime()
            if now.hour == settings.SCHEDULER_HOUR and last_run != now.date():
                last_run = now.date()
                run_daily_jobs()
            time.sleep(30)
        log.info("scheduler stopped")
