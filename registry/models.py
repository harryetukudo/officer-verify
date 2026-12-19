import uuid

from django.conf import settings
from django.db import models


class Station(models.Model):
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=200)
    division = models.CharField(max_length=200)
    official_phone = models.CharField(
        max_length=32, help_text="Official station line shown to the public. Never a personal number."
    )

    def __str__(self):
        return f"{self.name} ({self.division})"


class Officer(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        DISMISSED = "dismissed", "Dismissed"
        RETIRED = "retired", "Retired"
        DECEASED = "deceased", "Deceased"

    # Public fields (see public/serializers.py for the exact allowlist)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    service_number = models.CharField(max_length=32, unique=True)
    full_name = models.CharField(max_length=200)
    rank = models.CharField(max_length=64)
    station = models.ForeignKey(Station, on_delete=models.PROTECT, related_name="officers")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    card_serial = models.PositiveIntegerField(
        default=1, help_text="Raised on every card reissue; old QR codes stop verifying."
    )
    card_expires = models.DateField(null=True, blank=True)
    photo = models.CharField(
        max_length=255, blank=True, help_text="Path to photo. Shown publicly only if PUBLIC_SHOW_PHOTO is on."
    )

    # Never public. Officers on these assignments get the same answer as an unknown number.
    is_sensitive = models.BooleanField(
        default=False, help_text="Sensitive / undercover assignment: never confirmed through public channels."
    )
    # Private HR fields. Keep to what the authority actually needs (NDPA data minimisation).
    private_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["service_number"]

    def __str__(self):
        return f"{self.rank} {self.full_name} ({self.service_number})"

    def save(self, *args, **kwargs):
        self.service_number = normalise_service_number(self.service_number)
        super().save(*args, **kwargs)


def normalise_service_number(value: str) -> str:
    return "".join(ch for ch in (value or "").upper() if ch.isalnum())


# Changes to these fields, creating an officer, and reissuing a card
# need a second, different administrator to approve them.
SENSITIVE_FIELDS = {
    "service_number", "full_name", "rank", "station", "status",
    "card_expires", "photo", "is_sensitive",
}
EDITABLE_FIELDS = SENSITIVE_FIELDS | {"private_notes"}


class ChangeRequest(models.Model):
    class Kind(models.TextChoices):
        CREATE = "create", "Create officer"
        UPDATE = "update", "Update officer"
        REISSUE_CARD = "reissue_card", "Reissue card (revokes old QR codes)"

    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    kind = models.CharField(max_length=16, choices=Kind.choices)
    officer = models.ForeignKey(Officer, null=True, blank=True, on_delete=models.PROTECT, related_name="change_requests")
    changes = models.JSONField(default=dict, blank=True, help_text='e.g. {"status": "suspended"}; station by code')
    reason = models.TextField()
    state = models.CharField(max_length=16, choices=State.choices, default=State.PENDING)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    requested_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    batch = models.CharField(max_length=32, blank=True, db_index=True,
                             help_text="Set for requests created together by a bulk import.")

    class Meta:
        ordering = ["-requested_at"]
        permissions = [("approve_changerequest", "Can approve register changes")]

    def __str__(self):
        target = self.officer or self.changes.get("service_number", "new officer")
        return f"{self.get_kind_display()}: {target} [{self.state}]"
