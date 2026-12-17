"""The ONLY place officer data is turned into public output.

This is an allowlist: a field is public only if it is written here.
Home address, personal phone, family details, biometrics, private notes
and the sensitive-assignment flag are never included.
"""
from django.conf import settings
from django.utils import timezone


def public_officer(officer) -> dict:
    today = timezone.localdate()
    card_valid = bool(officer.card_expires and officer.card_expires >= today
                      and officer.status == officer.Status.ACTIVE)
    data = {
        "result": "confirmed",
        "name": officer.full_name,
        "service_number": officer.service_number,
        "rank": officer.rank,
        "station": officer.station.name,
        "division": officer.station.division,
        "station_phone": officer.station.official_phone,
        "status": officer.status,
        "status_label": officer.get_status_display(),
        "card_valid": card_valid,
        "card_expires": officer.card_expires.isoformat() if officer.card_expires else None,
    }
    if settings.PUBLIC_SHOW_PHOTO and officer.photo:
        data["photo"] = officer.photo
    return data


def unconfirmed() -> dict:
    """Same answer for 'no such number' and 'sensitive assignment', so neither can be told apart."""
    return {
        "result": "unconfirmed",
        "message": ("We cannot confirm this officer. Do not hand over money or documents. "
                    "Call the police control room to check."),
        "control_room_phone": settings.CONTROL_ROOM_PHONE,
    }
