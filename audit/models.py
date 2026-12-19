"""Append-only, hash-chained audit log.

Every entry stores the hash of the previous entry, so editing or deleting
any row breaks the chain from that point on (see `verify_chain`).
The application refuses updates and deletes; on PostgreSQL a trigger
(migration 0002) enforces the same rule inside the database.
"""
import hashlib
import json

from django.db import connection, models, transaction
from django.utils import timezone

GENESIS_HASH = "0" * 64


class AppendOnlyError(Exception):
    pass


def _canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


class AuditEntry(models.Model):
    seq = models.BigIntegerField(unique=True, editable=False)
    created_at = models.DateTimeField(editable=False)
    actor = models.CharField(max_length=150, editable=False)  # username, or "public:<channel>", "system"
    action = models.CharField(max_length=64, editable=False)
    object_type = models.CharField(max_length=64, blank=True, editable=False)
    object_id = models.CharField(max_length=64, blank=True, editable=False)
    data = models.JSONField(default=dict, editable=False)
    prev_hash = models.CharField(max_length=64, editable=False)
    hash = models.CharField(max_length=64, unique=True, editable=False)

    class Meta:
        ordering = ["seq"]
        verbose_name_plural = "audit entries"

    def __str__(self):
        return f"#{self.seq} {self.action} by {self.actor}"

    def compute_hash(self) -> str:
        body = _canonical({
            "seq": self.seq,
            "created_at": self.created_at.isoformat(),
            "actor": self.actor,
            "action": self.action,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "data": self.data,
            "prev_hash": self.prev_hash,
        })
        return hashlib.sha256(body.encode()).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise AppendOnlyError("Audit entries cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("Audit entries cannot be deleted.")


def record(actor, action, obj=None, data=None, object_type="", object_id=""):
    """Append an entry to the chain. Safe under concurrent writers."""
    if obj is not None:
        object_type = object_type or obj._meta.label
        object_id = object_id or str(obj.pk)
    actor_name = getattr(actor, "username", None) or str(actor)
    with transaction.atomic():
        # One writer at a time. On PostgreSQL an advisory lock serialises writers; SQLite
        # serialises writes itself. The unique `seq` column is a last line of defence.
        # Do NOT use select_for_update() here: it needs UPDATE permission on the table,
        # which the production app role deliberately does not have (audit/0003).
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(724001)")
        last = AuditEntry.objects.order_by("-seq").first()
        entry = AuditEntry(
            seq=(last.seq + 1) if last else 1,
            created_at=timezone.now(),
            actor=actor_name,
            action=action,
            object_type=object_type,
            object_id=str(object_id),
            data=json.loads(_canonical(data or {})),
            prev_hash=last.hash if last else GENESIS_HASH,
        )
        entry.hash = entry.compute_hash()
        entry.save()
    return entry


def verify_chain():
    """Return (ok, first_bad_seq_or_None)."""
    prev = GENESIS_HASH
    expected_seq = 1
    for entry in AuditEntry.objects.order_by("seq").iterator():
        if entry.seq != expected_seq or entry.prev_hash != prev or entry.compute_hash() != entry.hash:
            return False, entry.seq
        prev = entry.hash
        expected_seq += 1
    return True, None
