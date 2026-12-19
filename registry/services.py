"""Register changes. All edits go through here so they are approved and audited."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from audit.models import record

from .models import EDITABLE_FIELDS, SENSITIVE_FIELDS, ChangeRequest, Officer, Station, normalise_service_number


def _clean_changes(changes: dict) -> dict:
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise ValidationError(f"Fields cannot be changed this way: {sorted(unknown)}")
    if "status" in changes and changes["status"] not in Officer.Status.values:
        raise ValidationError(f"Unknown status {changes['status']!r}")
    if "station" in changes and not Station.objects.filter(code=changes["station"]).exists():
        raise ValidationError(f"Unknown station code {changes['station']!r}")
    return changes


def needs_second_approval(kind: str, changes: dict) -> bool:
    return kind != ChangeRequest.Kind.UPDATE or bool(set(changes) & SENSITIVE_FIELDS)


@transaction.atomic
def propose(user, kind, reason, officer=None, changes=None, batch=""):
    changes = _clean_changes(dict(changes or {}))
    if kind == ChangeRequest.Kind.CREATE:
        missing = {"service_number", "full_name", "rank", "station"} - set(changes)
        if missing:
            raise ValidationError(f"Missing fields for a new officer: {sorted(missing)}")
    elif officer is None:
        raise ValidationError("An existing officer is required.")
    if not reason.strip():
        raise ValidationError("A reason is required.")

    cr = ChangeRequest.objects.create(
        kind=kind, officer=officer, changes=changes, reason=reason, requested_by=user, batch=batch
    )
    record(user, "change.proposed", cr, {"kind": kind, "officer": officer and officer.service_number,
                                         "changes": changes, "reason": reason})
    if not needs_second_approval(kind, changes):
        _apply(cr, user, note="Non-sensitive change: applied without second approval.")
    return cr


@transaction.atomic
def approve(cr: ChangeRequest, approver, note=""):
    cr = ChangeRequest.objects.select_for_update().get(pk=cr.pk)
    if cr.state != ChangeRequest.State.PENDING:
        raise ValidationError("This request has already been decided.")
    if cr.requested_by_id == approver.pk:
        raise PermissionDenied("The person who proposed a change cannot approve it.")
    if not approver.has_perm("registry.approve_changerequest"):
        raise PermissionDenied("You are not an approver.")
    if cr.kind == ChangeRequest.Kind.CREATE:
        sn = normalise_service_number(cr.changes.get("service_number", ""))
        if Officer.objects.filter(service_number=sn).exists():
            raise ValidationError(f"{sn} is already in the register. Reject this request.")
    return _apply(cr, approver, note)


@transaction.atomic
def reject(cr: ChangeRequest, approver, note):
    cr = ChangeRequest.objects.select_for_update().get(pk=cr.pk)
    if cr.state != ChangeRequest.State.PENDING:
        raise ValidationError("This request has already been decided.")
    if not approver.has_perm("registry.approve_changerequest"):
        raise PermissionDenied("You are not an approver.")
    cr.state, cr.decided_by, cr.decided_at, cr.decision_note = (
        ChangeRequest.State.REJECTED, approver, timezone.now(), note)
    cr.save()
    record(approver, "change.rejected", cr, {"note": note})
    return cr


def _apply(cr: ChangeRequest, approver, note):
    values = dict(cr.changes)
    if "station" in values:
        values["station"] = Station.objects.get(code=values["station"])

    if cr.kind == ChangeRequest.Kind.CREATE:
        officer = Officer.objects.create(**values)
        cr.officer = officer
        before = {}
    else:
        officer = Officer.objects.select_for_update().get(pk=cr.officer_id)
        before = {k: _plain(getattr(officer, k)) for k in values}
        for k, v in values.items():
            setattr(officer, k, v)
        if cr.kind == ChangeRequest.Kind.REISSUE_CARD:
            officer.card_serial += 1
        officer.save()

    cr.state, cr.decided_by, cr.decided_at, cr.decision_note = (
        ChangeRequest.State.APPROVED, approver, timezone.now(), note)
    cr.save()
    record(approver, "change.applied", cr, {
        "officer": officer.service_number, "kind": cr.kind, "before": before,
        "after": {k: _plain(getattr(officer, k)) for k in values},
        "card_serial": officer.card_serial, "requested_by": cr.requested_by.username,
    })
    return cr


def _plain(v):
    return v.code if isinstance(v, Station) else v
