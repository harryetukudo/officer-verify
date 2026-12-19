"""Outgoing SMS: fitting text into one message, providers, and the retrying outbox.

The inbound webhook (views.sms_webhook) works out the reply and calls queue_reply(). That
stores an OutboundSms row and tries to send it at once; if the provider is down, the
scheduler retries it (send_pending_sms) for SMS_RETRY_MINUTES.

Providers:
  console         logs the reply (development, tests). CONSOLE_OUTBOX keeps the last 100.
  africastalking  Africa's Talking messaging API (AT_USERNAME "sandbox" = their sandbox).
"""
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import OutboundSms, hash_identifier

log = logging.getLogger("public.sms")

# ---------- message length ----------

GSM7_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
GSM7_EXTENDED = set("^{}\\[~]|€\f")  # each takes two characters' room


def is_gsm7(text: str) -> bool:
    return all(c in GSM7_BASIC or c in GSM7_EXTENDED for c in text)


def sms_length(text: str) -> int:
    """Room the text takes in one message: GSM-7 counts extended characters twice."""
    if is_gsm7(text):
        return sum(2 if c in GSM7_EXTENDED else 1 for c in text)
    return len(text.encode("utf-16-le")) // 2


def single_sms_limit(text: str) -> int:
    return 160 if is_gsm7(text) else 70


def fits_one_sms(text: str) -> bool:
    return sms_length(text) <= single_sms_limit(text)


def truncate(text: str, limit: int) -> str:
    """Cut at a word boundary and add '..' (GSM-7 safe) if the text is longer than limit."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 2].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return cut + ".."


# ---------- providers ----------

@dataclass
class SendResult:
    ok: bool
    message_id: str = ""
    cost: str = ""
    error: str = ""
    retry: bool = False  # worth trying again later (network trouble, provider error)


CONSOLE_OUTBOX: list[dict] = []


class ConsoleProvider:
    name = "console"

    def send(self, to, body, sender="", link_id=""):
        CONSOLE_OUTBOX.append({"to": to, "body": body, "sender": sender, "link_id": link_id})
        del CONSOLE_OUTBOX[:-100]
        log.info("console SMS to %s…: %s", hash_identifier(to)[:8], body)
        return SendResult(ok=True, message_id=f"console-{len(CONSOLE_OUTBOX)}")


class AfricasTalkingProvider:
    """https://api.africastalking.com/version1/messaging, as used by their official SDKs.

    Bulk (ordinary) replies:  username, to, message, from, bulkSMSMode=1.
    Premium/on-demand replies: content.africastalking.com, bulkSMSMode=0 and the incoming linkId.
    """
    name = "africastalking"
    ACCEPTED = {100, 101, 102}  # Processed, Success, Queued

    def __init__(self, username, api_key, premium=False, timeout=8):
        self.username, self.api_key, self.premium, self.timeout = username, api_key, premium, timeout

    def url(self):
        if self.username == "sandbox":
            return "https://api.sandbox.africastalking.com/version1/messaging"
        host = "content" if self.premium else "api"
        return f"https://{host}.africastalking.com/version1/messaging"

    def send(self, to, body, sender="", link_id=""):
        data = {"username": self.username, "to": to, "message": body}
        if sender:
            data["from"] = sender
        if self.premium:
            data.update(bulkSMSMode="0", linkId=link_id)
        else:
            data["bulkSMSMode"] = "1"
        req = urllib.request.Request(
            self.url(), data=urllib.parse.urlencode(data).encode(), method="POST",
            headers={"Accept": "application/json", "apiKey": self.api_key,
                     "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            # 5xx: their side, try again. 4xx: our request or account (bad key, no credit).
            detail = e.read().decode(errors="replace")[:120]
            return SendResult(ok=False, error=f"HTTP {e.code}: {detail}", retry=e.code >= 500)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return SendResult(ok=False, error=f"network: {e}"[:200], retry=True)
        except ValueError:
            return SendResult(ok=False, error="response was not JSON", retry=True)
        return self.parse(payload)

    def parse(self, payload) -> SendResult:
        data = payload.get("SMSMessageData") or {}
        recipients = data.get("Recipients") or []
        if not recipients:
            return SendResult(ok=False, error=str(data.get("Message") or "no recipients")[:200])
        r = recipients[0]
        try:
            code = int(r.get("statusCode"))
        except (TypeError, ValueError):
            code = 0
        if code in self.ACCEPTED:
            return SendResult(ok=True, message_id=str(r.get("messageId", "")), cost=str(r.get("cost", "")))
        return SendResult(ok=False, error=f"{code} {r.get('status', '')}"[:200], retry=code >= 500)


def get_provider():
    if settings.SMS_PROVIDER == "africastalking":
        return AfricasTalkingProvider(settings.AT_USERNAME, settings.AT_API_KEY,
                                      premium=settings.AT_PREMIUM, timeout=settings.SMS_SEND_TIMEOUT)
    if settings.SMS_PROVIDER == "console":
        return ConsoleProvider()
    raise ValueError(f"Unknown SMS_PROVIDER {settings.SMS_PROVIDER!r}")


# ---------- outbox ----------

def _forget(msg: OutboundSms):
    """Drop the phone number and text once they are no longer needed."""
    msg.to = ""
    msg.body = ""
    msg.link_id = ""


def deliver(msg: OutboundSms, provider=None) -> OutboundSms:
    provider = provider or get_provider()
    msg.attempts += 1
    result = provider.send(msg.to, msg.body, sender=msg.sender, link_id=msg.link_id)
    now = timezone.now()
    if result.ok:
        msg.status = OutboundSms.Status.SENT
        msg.provider_message_id = result.message_id[:128]
        msg.cost = result.cost[:32]
        msg.sent_at = now
        msg.last_error = ""
        _forget(msg)
    else:
        msg.last_error = result.error[:200]
        expired = now - msg.created_at > timedelta(minutes=settings.SMS_RETRY_MINUTES)
        if result.retry and msg.attempts < settings.SMS_MAX_ATTEMPTS and not expired:
            msg.next_attempt_at = now + timedelta(minutes=2 ** (msg.attempts - 1))  # 1, 2, 4, 8 min
        else:
            msg.status = OutboundSms.Status.FAILED
            _forget(msg)
        log.warning("SMS %s attempt %d failed: %s", msg.pk, msg.attempts, msg.last_error)
    msg.save()
    return msg


def queue_reply(to: str, body: str, sender: str = "", link_id: str = "") -> OutboundSms:
    msg = OutboundSms.objects.create(
        to=to[:32], to_hash=hash_identifier(to), body=body, link_id=link_id[:128],
        sender=(settings.SMS_SENDER_ID or sender)[:32], provider=settings.SMS_PROVIDER)
    return deliver(msg)


def send_pending(limit=100) -> int:
    """Retry queued replies whose time has come. Returns how many were attempted."""
    provider = get_provider()
    done = 0
    while done < limit:
        with transaction.atomic():
            msg = (OutboundSms.objects.select_for_update(skip_locked=True)
                   .filter(status=OutboundSms.Status.QUEUED, next_attempt_at__lte=timezone.now())
                   .order_by("next_attempt_at").first())
            if msg is None:
                break
            deliver(msg, provider)
        done += 1
    return done


DELIVERY_STATUS = {
    "success": OutboundSms.Status.DELIVERED,
    "failed": OutboundSms.Status.UNDELIVERED,
    "rejected": OutboundSms.Status.UNDELIVERED,
}


def record_delivery(message_id: str, status: str) -> bool:
    new = DELIVERY_STATUS.get((status or "").strip().lower())
    if not message_id or new is None:
        return False  # e.g. "Sent", "Buffered": not final yet
    return OutboundSms.objects.filter(provider_message_id=message_id).update(status=new) > 0
