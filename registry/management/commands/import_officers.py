from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from registry import importer


class Command(BaseCommand):
    help = ("Check a CSV of officers and, with --submit, create one 'Create officer' change request per row "
            "for a second person to approve. Without --submit nothing is saved.")

    def add_arguments(self, parser):
        parser.add_argument("csv_file")
        parser.add_argument("--as", dest="username", required=True,
                            help="Staff user the requests are filed under (they cannot approve them).")
        parser.add_argument("--submit", action="store_true", help="Create the change requests.")

    def handle(self, csv_file, username, submit=False, **opts):
        user = get_user_model().objects.filter(username=username, is_staff=True, is_active=True).first()
        if user is None:
            raise CommandError(f"No active staff user {username!r}.")
        if not user.has_perm("registry.add_changerequest"):
            raise CommandError(f"{username} may not propose register changes.")
        path = Path(csv_file)
        result = importer.parse(path.read_bytes())
        for e in result.file_errors:
            self.stderr.write(f"ERROR: {e}")
        for r in result.rows:
            for e in r.errors:
                self.stderr.write(f"line {r.line}: ERROR: {e}")
            for w in r.warnings:
                self.stdout.write(f"line {r.line}: warning: {w}")
        if not result.ok:
            raise CommandError(f"Nothing saved: {result.error_count} problem(s).")
        if not submit:
            self.stdout.write(self.style.SUCCESS(f"{len(result.rows)} officers OK. Run again with --submit to file them."))
            return
        try:
            batch, n = importer.commit(user, result.rows, path.name, result.sha256)
        except ValueError as e:
            raise CommandError(str(e))
        self.stdout.write(self.style.SUCCESS(f"{n} officers submitted as batch {batch} for approval."))
