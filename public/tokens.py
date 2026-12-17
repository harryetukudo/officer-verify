"""Signed, expiring QR tokens printed on officer ID cards.

The token carries the officer's public UUID and card serial. It is signed
with the server key, expires with the card (or after QR_TOKEN_MAX_DAYS),
and stops working as soon as a card is reissued (serial bumped).
"""
from datetime import date, datetime, time, timedelta, timezone as dt_tz

from django.conf import settings
from django.core import signing

SALT = "officer-card-qr-v1"


def issue(officer) -> str:
    latest = date.today() + timedelta(days=settings.QR_TOKEN_MAX_DAYS)
    expires = min(officer.card_expires, latest) if officer.card_expires else latest
    exp = int(datetime.combine(expires, time.max, dt_tz.utc).timestamp())
    return signing.dumps({"o": str(officer.public_id), "c": officer.card_serial, "e": exp},
                         salt=SALT, compress=True)


def resolve(token: str):
    """Return the Officer, or None if the token is forged, expired or revoked."""
    from registry.models import Officer

    try:
        payload = signing.loads(token, salt=SALT)
    except signing.BadSignature:
        return None
    if payload.get("e", 0) < datetime.now(dt_tz.utc).timestamp():
        return None
    officer = Officer.objects.select_related("station").filter(public_id=payload.get("o")).first()
    if officer is None or officer.card_serial != payload.get("c"):
        return None
    return officer
