from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.contrib.sessions.models import Session
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from audit.models import record


class Command(BaseCommand):
    help = ("Remove a staff member's authenticator and backup codes (e.g. lost phone) and end their sessions. "
            "They set up a new authenticator at next login. Confirm their identity in person first.")

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--reason", required=True)
        parser.add_argument("--by", required=True, help="Who authorised this reset.")

    def handle(self, username, reason, by, **opts):
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise CommandError("No such user.")
        n = TOTPDevice.objects.filter(user=user).delete()[0] + StaticDevice.objects.filter(user=user).delete()[0]
        ended = 0
        for s in Session.objects.all():
            if s.get_decoded().get("_auth_user_id") == str(user.pk):
                s.delete()
                ended += 1
        record(f"system:reset_2fa ({by})", "auth.2fa_reset", user, {"reason": reason, "sessions_ended": ended})
        self.stdout.write(f"Reset two-step login for {username} ({n} records removed, {ended} sessions ended).")
