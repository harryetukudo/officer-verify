from registry.models import Officer, normalise_service_number

from .models import LookupLog, hash_identifier
from .ratelimit import allow
from .serializers import public_officer, unconfirmed

RATE_LIMITED = {"result": "rate_limited",
                "message": "Too many checks. Please wait a few minutes and try again."}


def find_public_officer(service_number: str):
    """Exact match only: there is deliberately no search or list."""
    sn = normalise_service_number(service_number)
    if not sn:
        return None
    return (Officer.objects.select_related("station")
            .filter(service_number=sn, is_sensitive=False).first())


def lookup(service_number: str, channel: str, requester: str) -> dict:
    rid = hash_identifier(requester)
    query = normalise_service_number(service_number)[:64]
    if not allow(f"lookup_{channel}", rid):
        LookupLog.objects.create(channel=channel, requester_hash=rid, query=query, outcome="rate_limited")
        return RATE_LIMITED
    officer = find_public_officer(service_number)
    result = public_officer(officer) if officer else unconfirmed()
    LookupLog.objects.create(channel=channel, requester_hash=rid, query=query, outcome=result["result"])
    return result
