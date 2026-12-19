import hmac
import json

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from registry.models import Officer

from . import tokens
from .forms import ReportForm, ReportStatusForm, VerifyForm
from .lookup import RATE_LIMITED, lookup
from .models import LookupLog, Report, hash_identifier
from .ratelimit import allow, client_ip
from .serializers import public_officer, unconfirmed
from .sms import queue_reply, record_delivery
from .text import fit_sms, fit_ussd, lookup_text, report_status_text


def _no_store(resp):
    resp["Cache-Control"] = "no-store"
    resp["X-Robots-Tag"] = "noindex, nofollow"
    return resp


def qr_lookup(token: str, requester: str) -> dict:
    rid = hash_identifier(requester)
    if not allow("lookup_qr", rid):
        LookupLog.objects.create(channel="qr", requester_hash=rid, query="", outcome="rate_limited")
        return RATE_LIMITED
    officer = tokens.resolve(token)
    if officer is None or officer.is_sensitive:
        result = {**unconfirmed(), "message": (
            "This QR code is not valid: it may be fake, expired or from a replaced card. "
            "Do not hand over money or documents. Call the police control room.")}
        LookupLog.objects.create(channel="qr", requester_hash=rid, query="", outcome="invalid_qr")
        return result
    LookupLog.objects.create(channel="qr", requester_hash=rid, query=officer.service_number, outcome="confirmed")
    return public_officer(officer)


def find_report(reference: str, requester: str):
    if not allow("report_status", hash_identifier(requester)):
        return None
    return Report.objects.filter(reference=reference.strip().upper()).first()


# ---------- Web ----------

@require_http_methods(["GET", "HEAD", "POST"])
def verify_page(request):
    form = VerifyForm(request.POST or None)
    result = None
    if request.method == "POST" and form.is_valid():
        result = lookup(form.cleaned_data["service_number"], "web", client_ip(request))
    return _no_store(render(request, "public/verify.html", {"form": form, "result": result}))


@require_GET
def qr_page(request, token):
    result = qr_lookup(token, client_ip(request))
    return _no_store(render(request, "public/verify.html", {"form": VerifyForm(), "result": result, "via_qr": True}))


@require_http_methods(["GET", "HEAD", "POST"])
def report_page(request):
    form = ReportForm(request.POST or None)
    if request.method == "POST":
        if not allow("report_submit", hash_identifier(client_ip(request))):
            form.add_error(None, RATE_LIMITED["message"])
        elif form.is_valid():
            report = form.save(commit=False)
            report.channel = "web"
            report.save()
            return _no_store(render(request, "public/report_done.html", {"report": report}))
    return _no_store(render(request, "public/report.html", {"form": form}))


@require_http_methods(["GET", "HEAD", "POST"])
def report_status_page(request):
    form = ReportStatusForm(request.POST or None)
    report, searched = None, False
    if request.method == "POST" and form.is_valid():
        searched = True
        report = find_report(form.cleaned_data["reference"], client_ip(request))
    return _no_store(render(request, "public/report_status.html",
                            {"form": form, "report": report, "searched": searched}))


# ---------- JSON API (for the mobile app) ----------

@require_GET
def api_info(request):
    """Contact details and channels the mobile app shows, cached on the phone for offline use."""
    resp = JsonResponse({
        "authority_name": settings.AUTHORITY_NAME,
        "control_room_phone": settings.CONTROL_ROOM_PHONE,
        "ussd_code": settings.USSD_CODE,
        "sms_number": settings.SMS_NUMBER,
        "public_base_url": settings.PUBLIC_BASE_URL,
        "is_prototype": settings.IS_PROTOTYPE,
        "report_categories": [{"value": v, "label": l} for v, l in Report.Category.choices],
    })
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


@require_GET
def api_verify(request):
    return _no_store(JsonResponse(lookup(request.GET.get("service_number", ""), "api", client_ip(request))))


@require_GET
def api_qr(request, token):
    return _no_store(JsonResponse(qr_lookup(token, client_ip(request))))


@csrf_exempt
@require_POST
def api_report_create(request):
    if not allow("report_submit", hash_identifier(client_ip(request))):
        return JsonResponse(RATE_LIMITED, status=429)
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    form = ReportForm({**body, "anonymous": body.get("anonymous", True)})
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    report = form.save(commit=False)
    report.channel = "api"
    report.save()
    return JsonResponse({"reference": report.reference, "status": report.status}, status=201)


@require_GET
def api_report_status(request, reference):
    report = find_report(reference, client_ip(request))
    if report is None:
        return JsonResponse({"error": "Not found"}, status=404)
    return _no_store(JsonResponse({"reference": report.reference, "status": report.status,
                                   "status_label": report.get_status_display(),
                                   "update": report.public_update}))


# ---------- SMS / USSD gateway webhooks ----------
# Field names follow Africa's Talking; other providers can be mapped onto them.
# The gateway proves itself with the shared secret, as the X-Gateway-Secret header or as
# ?key=... in the callback URL (for providers that cannot set headers; gunicorn's access
# log leaves out query strings and Caddy keeps no access log).

def _gateway_ok(request) -> bool:
    secret = settings.GATEWAY_SHARED_SECRET
    given = request.headers.get("X-Gateway-Secret") or request.GET.get("key", "")
    return bool(secret) and hmac.compare_digest(secret.encode(), given.encode())


def sms_reply_text(sender: str, text: str) -> str:
    words = text.strip().split()
    if not words:
        return "Send VERIFY <service number> to check an officer, or STATUS <reference> for a report."
    if words[0].upper() == "STATUS" and len(words) > 1:
        return fit_sms(report_status_text(find_report(words[1], sender)))
    sn = " ".join(words[1:] if words[0].upper() == "VERIFY" else words)
    return lookup_text(lookup(sn, "sms", sender), sms=True)


@csrf_exempt
@require_POST
def sms_webhook(request):
    """Incoming SMS: from, text, to, id, linkId. 'VERIFY AB12345', 'AB12345' or 'STATUS RPT-XXXX'.

    The reply is sent through SMS_PROVIDER (see public/sms.py), not returned to the gateway.
    """
    if not _gateway_ok(request):
        return HttpResponseForbidden()
    sender = request.POST.get("from", "").strip()
    if not sender:
        return HttpResponse(status=400)
    message_id = request.POST.get("id", "").strip()
    # Gateways retry callbacks they think failed: answer each message only once.
    if message_id and not cache.add(f"sms-in:{hash_identifier(message_id)}", 1, 2 * 24 * 3600):
        return JsonResponse({"status": "duplicate"})
    try:
        reply = sms_reply_text(sender, request.POST.get("text", ""))
        msg = queue_reply(sender, reply, sender=request.POST.get("to", ""),
                          link_id=request.POST.get("linkId", ""))
    except Exception:
        if message_id:  # let the gateway's retry through
            cache.delete(f"sms-in:{hash_identifier(message_id)}")
        raise
    return JsonResponse({"status": msg.status})


@csrf_exempt
@require_POST
def sms_delivery_webhook(request):
    """Delivery report for a reply: id (the provider's message id) and status (Success, Failed, ...)."""
    if not _gateway_ok(request):
        return HttpResponseForbidden()
    record_delivery(request.POST.get("id", "").strip(), request.POST.get("status", ""))
    return HttpResponse("OK", content_type="text/plain")


USSD_CATEGORIES = [Report.Category.IMPERSONATION, Report.Category.EXTORTION,
                   Report.Category.MISCONDUCT, Report.Category.OTHER]


@csrf_exempt
@require_POST
def ussd_webhook(request):
    """Stateless USSD menu. Body: sessionId, phoneNumber, text ('1*AB12345'). Reply starts CON or END."""
    if not _gateway_ok(request):
        return HttpResponseForbidden()
    phone = request.POST.get("phoneNumber", "")
    parts = [p for p in request.POST.get("text", "").split("*")] if request.POST.get("text") else []

    def con(msg):
        return HttpResponse("CON " + fit_ussd(msg), content_type="text/plain")

    def end(msg):
        return HttpResponse("END " + fit_ussd(msg), content_type="text/plain")

    if not parts:
        return con("Police officer check\n1. Verify an officer\n2. Report a problem\n3. Check a report")
    choice = parts[0]
    if choice == "1":
        if len(parts) == 1:
            return con("Enter the officer's service number:")
        return end(lookup_text(lookup(parts[1], "ussd", phone)))
    if choice == "2":
        if len(parts) == 1:
            return con("What happened?\n1. Fake police\n2. Bribe/extortion\n3. Misconduct\n4. Other")
        try:
            category = USSD_CATEGORIES[int(parts[1]) - 1]
        except (ValueError, IndexError):
            return end("Invalid choice.")
        if len(parts) == 2:
            return con("Briefly say what happened and where:")
        if len(parts) == 3:
            return con("1. Stay anonymous\n2. Police may call me back on this number")
        if not allow("report_submit", hash_identifier(phone)):
            return end(RATE_LIMITED["message"])
        anonymous = parts[3] != "2"
        report = Report.objects.create(category=category, description=parts[2][:4000], channel="ussd",
                                       anonymous=anonymous, contact_phone="" if anonymous else phone)
        return end(f"Report received. Your reference is {report.reference}. Keep it to check progress.")
    if choice == "3":
        if len(parts) == 1:
            return con("Enter your reference number:")
        return end(report_status_text(find_report(parts[1], phone)))
    return end("Invalid choice.")
