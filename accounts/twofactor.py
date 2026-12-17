"""Helpers for TOTP (authenticator app) and one-time backup codes."""
import io
from base64 import b32encode

from django.conf import settings
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.qr import write_qrcode_image

BACKUP_DEVICE = "backup codes"
TOTP_DEVICE = "authenticator app"


def confirmed_totp(user):
    return TOTPDevice.objects.filter(user=user, confirmed=True).first()


def pending_totp(user):
    """The not-yet-confirmed device for first-time setup (created once, reused until confirmed)."""
    device = TOTPDevice.objects.filter(user=user, confirmed=False).first()
    if device is None:
        device = TOTPDevice.objects.create(user=user, name=TOTP_DEVICE, confirmed=False)
    return device


def qr_svg(device) -> str:
    out = io.BytesIO()
    write_qrcode_image(device.config_url, out)
    svg = out.getvalue().decode()
    return svg[svg.index("<svg"):]  # drop the XML prologue so it can be inlined


def readable_key(device) -> str:
    key = b32encode(device.bin_key).decode()
    return " ".join(key[i:i + 4] for i in range(0, len(key), 4))


def new_backup_codes(user):
    """Replace any old backup codes with a fresh set and return them (shown once)."""
    StaticDevice.objects.filter(user=user).delete()
    device = StaticDevice.objects.create(user=user, name=BACKUP_DEVICE, confirmed=True)
    codes = [StaticToken.random_token() for _ in range(settings.TWO_FACTOR_BACKUP_CODES)]
    StaticToken.objects.bulk_create(StaticToken(device=device, token=c) for c in codes)
    return codes


def verify(user, code):
    """Return (device, method) for a valid authenticator or backup code, else (None, None)."""
    code = "".join(code.split()).lower()
    totp = confirmed_totp(user)
    if totp and code.isdigit() and totp.verify_token(code):
        return totp, "authenticator"
    backup = StaticDevice.objects.filter(user=user, confirmed=True).first()
    if backup and not code.isdigit() and backup.verify_token(code):
        return backup, "backup_code"
    return None, None


def is_throttled(user) -> bool:
    totp = confirmed_totp(user)
    return bool(totp and not totp.verify_is_allowed()[0])
