from django.conf import settings


def site(request):
    return {k.lower(): getattr(settings, k) for k in (
        "AUTHORITY_NAME", "CONTROL_ROOM_PHONE", "USSD_CODE", "SMS_NUMBER", "IS_PROTOTYPE")}
