import hashlib
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I: easy to read out over the phone


def new_reference():
    return "RPT-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(8))


def hash_identifier(value: str) -> str:
    """Salted hash of an IP or phone number, so abuse can be spotted without storing the raw value."""
    return hashlib.sha256((settings.IDENTIFIER_HASH_SALT + (value or "")).encode()).hexdigest()


class LookupLog(models.Model):
    """One row per public lookup. Purge after LOOKUP_LOG_RETENTION_DAYS (purge_lookup_logs)."""
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    channel = models.CharField(max_length=8)  # web, api, qr, sms, ussd
    requester_hash = models.CharField(max_length=64, db_index=True)
    query = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16)  # confirmed, unconfirmed, invalid_qr, rate_limited


class Report(models.Model):
    class Category(models.TextChoices):
        IMPERSONATION = "impersonation", "Someone pretending to be police"
        MISCONDUCT = "misconduct", "Misconduct by an officer"
        EXTORTION = "extortion", "Extortion or bribe demand"
        COMMENDATION = "commendation", "Commendation"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        UNDER_REVIEW = "under_review", "Under review"
        REFERRED = "referred", "Referred for investigation"
        CLOSED = "closed", "Closed"

    reference = models.CharField(max_length=16, unique=True, default=new_reference, editable=False)
    category = models.CharField(max_length=16, choices=Category.choices)
    description = models.TextField(max_length=4000)
    service_number = models.CharField(max_length=32, blank=True, help_text="As given by the reporter.")
    location = models.CharField(max_length=200, blank=True)
    incident_at = models.DateTimeField(null=True, blank=True)
    anonymous = models.BooleanField(default=True)
    contact_name = models.CharField(max_length=200, blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    channel = models.CharField(max_length=8, default="web")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECEIVED)
    public_update = models.TextField(blank=True, help_text="Short note the reporter sees when checking the reference.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reference} ({self.get_category_display()})"

    def save(self, *args, **kwargs):
        if self.anonymous:
            self.contact_name = self.contact_phone = ""
        super().save(*args, **kwargs)


class OutboundSms(models.Model):
    """One SMS reply. The phone number and text are blanked once it is sent or given up on;
    only the hashed number, the provider's message id and the delivery status stay
    (purged with the lookup logs)."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent to provider"
        FAILED = "failed", "Failed"
        DELIVERED = "delivered", "Delivered"
        UNDELIVERED = "undelivered", "Not delivered"

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    to = models.CharField(max_length=32, blank=True)
    to_hash = models.CharField(max_length=64, db_index=True)
    sender = models.CharField(max_length=32, blank=True)
    body = models.TextField(blank=True)
    link_id = models.CharField(max_length=128, blank=True)
    provider = models.CharField(max_length=32)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    provider_message_id = models.CharField(max_length=128, blank=True, db_index=True)
    cost = models.CharField(max_length=32, blank=True)
    last_error = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "outgoing SMS"
        verbose_name_plural = "outgoing SMS"

    def __str__(self):
        return f"SMS {self.pk} ({self.status})"
