"""Fixed-window rate limits held in the Django cache (use Redis in production)."""
from django.conf import settings
from django.core.cache import cache


def allow(bucket: str, key: str) -> bool:
    limit, window = settings.RATE_LIMITS[bucket]
    cache_key = f"rl:{bucket}:{key}"
    cache.add(cache_key, 0, timeout=window)
    try:
        count = cache.incr(cache_key)
    except ValueError:  # expired between add and incr
        cache.set(cache_key, 1, timeout=window)
        count = 1
    return count <= limit


def client_ip(request) -> str:
    # Only trust X-Forwarded-For when deployed behind a proxy you control.
    # Use the LAST entry: it is the one our own proxy added. Earlier entries
    # come from the client and can be made up to dodge rate limits.
    if settings.TRUST_X_FORWARDED_FOR:
        fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if fwd:
            return fwd.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "")
