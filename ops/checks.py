"""Startup checks that refuse an unsafe production configuration.

Run by the container before gunicorn starts: `manage.py check --deploy --fail-level ERROR`.
"""
from django.conf import settings
from django.core.checks import Error, Tags, Warning, register


@register(Tags.security, deploy=True)
def production_settings(app_configs, **kwargs):
    if settings.DEBUG:
        return []
    problems = []
    if "redis" not in settings.CACHES["default"]["BACKEND"].lower():
        problems.append(Error(
            "REDIS_URL is not set: each server process would keep its own rate-limit counts.",
            hint="Set REDIS_URL, e.g. redis://redis:6379/0", id="ops.E001"))
    if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
        problems.append(Error("Production must use PostgreSQL (the audit log's database trigger needs it).",
                              hint="Set POSTGRES_DB and the other POSTGRES_* variables.", id="ops.E002"))
    if settings.IDENTIFIER_HASH_SALT == settings.SECRET_KEY:
        problems.append(Warning(
            "IDENTIFIER_HASH_SALT is not set, so it falls back to SECRET_KEY. Rotating the key would then "
            "break the link between old and new lookup-log hashes.", id="ops.W001"))
    if settings.ADMIN_URL == "staff-admin/":
        problems.append(Warning("ADMIN_URL is the default. Use a less guessable path.", id="ops.W002"))
    if not settings.GATEWAY_SHARED_SECRET:
        problems.append(Warning("GATEWAY_SHARED_SECRET is empty: the SMS/USSD endpoints refuse every request.",
                                id="ops.W003"))
    if not settings.DB_APP_ROLE:
        problems.append(Warning(
            "DB_APP_ROLE is not set: the app may be connecting as the database owner, which can drop the "
            "audit log's protections.", id="ops.W004"))
    if not settings.AUDIT_ANCHOR_WEBHOOK:
        problems.append(Warning(
            "AUDIT_ANCHOR_WEBHOOK is not set: no copy of the audit chain's latest hash is kept off this server.",
            id="ops.W005"))
    if settings.SMS_PROVIDER == "console":
        problems.append(Warning(
            "SMS_PROVIDER is 'console': replies to text messages are logged, not sent.",
            hint="Set SMS_PROVIDER=africastalking with AT_USERNAME and AT_API_KEY.", id="ops.W006"))
    elif settings.SMS_PROVIDER == "africastalking":
        if not (settings.AT_USERNAME and settings.AT_API_KEY):
            problems.append(Error("SMS_PROVIDER is africastalking but AT_USERNAME or AT_API_KEY is empty.",
                                  id="ops.E003"))
        elif settings.AT_USERNAME == "sandbox":
            problems.append(Warning("AT_USERNAME is 'sandbox': replies go to Africa's Talking's simulator, "
                                    "not to real phones.", id="ops.W007"))
    else:
        problems.append(Error(f"Unknown SMS_PROVIDER {settings.SMS_PROVIDER!r}.",
                              hint="Use africastalking or console.", id="ops.E004"))
    return problems
