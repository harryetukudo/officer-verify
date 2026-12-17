from django.contrib.auth.models import Permission, User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from accounts.testing import login_verified
from audit.models import AuditEntry, verify_chain

from . import services
from .models import ChangeRequest, Officer, Station


def make_users():
    clerk = User.objects.create_user("clerk", password="x", is_staff=True)
    approver = User.objects.create_user("approver", password="x", is_staff=True)
    approver2 = User.objects.create_user("approver2", password="x", is_staff=True)
    perm = Permission.objects.get(codename="approve_changerequest")
    approver.user_permissions.add(perm)
    approver2.user_permissions.add(perm)
    return clerk, User.objects.get(pk=approver.pk), User.objects.get(pk=approver2.pk)


NEW = dict(service_number="ab 123/45", full_name="Test Officer", rank="Sergeant", station="S1",
           card_expires="2030-01-01")


class ChangeRequestTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        Station.objects.create(code="S2", name="Two", division="D", official_phone="0701")
        self.clerk, self.approver, self.approver2 = make_users()

    def test_create_needs_second_approval(self):
        cr = services.propose(self.clerk, ChangeRequest.Kind.CREATE, "Enrol", changes=NEW)
        self.assertEqual(cr.state, "pending")
        self.assertFalse(Officer.objects.exists())
        services.approve(cr, self.approver)
        o = Officer.objects.get()
        self.assertEqual(o.service_number, "AB12345")  # normalised
        self.assertEqual(o.station.code, "S1")

    def test_cannot_approve_own_request(self):
        cr = services.propose(self.approver, ChangeRequest.Kind.CREATE, "Enrol", changes=NEW)
        with self.assertRaises(PermissionDenied):
            services.approve(cr, self.approver)
        services.approve(cr, self.approver2)

    def test_non_approver_cannot_approve(self):
        other = User.objects.create_user("other", is_staff=True)
        cr = services.propose(self.approver, ChangeRequest.Kind.CREATE, "Enrol", changes=NEW)
        with self.assertRaises(PermissionDenied):
            services.approve(cr, other)

    def test_cannot_decide_twice(self):
        cr = services.propose(self.clerk, ChangeRequest.Kind.CREATE, "Enrol", changes=NEW)
        services.approve(cr, self.approver)
        with self.assertRaises(ValidationError):
            services.reject(cr, self.approver2, "late")

    def _officer(self):
        cr = services.propose(self.clerk, ChangeRequest.Kind.CREATE, "Enrol", changes=NEW)
        services.approve(cr, self.approver)
        return Officer.objects.get()

    def test_status_change_is_sensitive_and_audited(self):
        o = self._officer()
        cr = services.propose(self.clerk, ChangeRequest.Kind.UPDATE, "Disciplinary", o, {"status": "suspended"})
        o.refresh_from_db()
        self.assertEqual(o.status, "active")
        services.approve(cr, self.approver)
        o.refresh_from_db()
        self.assertEqual(o.status, "suspended")
        applied = AuditEntry.objects.filter(action="change.applied").last()
        self.assertEqual(applied.data["before"], {"status": "active"})
        self.assertEqual(applied.data["after"], {"status": "suspended"})
        self.assertEqual(applied.data["requested_by"], "clerk")
        self.assertEqual(applied.actor, "approver")
        self.assertEqual(verify_chain(), (True, None))

    def test_non_sensitive_change_applies_immediately(self):
        o = self._officer()
        cr = services.propose(self.clerk, ChangeRequest.Kind.UPDATE, "Note", o, {"private_notes": "x"})
        self.assertEqual(cr.state, "approved")
        o.refresh_from_db()
        self.assertEqual(o.private_notes, "x")

    def test_reissue_card_bumps_serial(self):
        o = self._officer()
        cr = services.propose(self.clerk, ChangeRequest.Kind.REISSUE_CARD, "Lost card", o, {"card_expires": "2031-01-01"})
        services.approve(cr, self.approver)
        o.refresh_from_db()
        self.assertEqual(o.card_serial, 2)

    def test_rejects_unknown_fields_and_values(self):
        o = self._officer()
        for bad in ({"card_serial": 9}, {"status": "promoted"}, {"station": "NOPE"}, {"public_id": "x"}):
            with self.assertRaises(ValidationError):
                services.propose(self.clerk, ChangeRequest.Kind.UPDATE, "x", o, bad)

    def test_reason_required(self):
        with self.assertRaises(ValidationError):
            services.propose(self.clerk, ChangeRequest.Kind.CREATE, "  ", changes=NEW)


class AdminTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        self.clerk, self.approver, _ = make_users()
        self.clerk.is_superuser = True  # simplest way to give the clerk admin access in a test
        self.clerk.save()

    def test_officers_cannot_be_added_or_edited_directly(self):
        login_verified(self.client, self.clerk)
        self.assertEqual(self.client.get("/staff-admin/registry/officer/add/").status_code, 403)

    def test_change_request_via_admin_then_self_approval_blocked(self):
        login_verified(self.client, self.clerk)
        resp = self.client.post("/staff-admin/registry/changerequest/add/", {
            "kind": "create", "changes": '{"service_number":"X1","full_name":"A","rank":"Cpl","station":"S1"}',
            "reason": "Enrol"})
        self.assertEqual(resp.status_code, 302, resp.content[:2000])
        cr = ChangeRequest.objects.get()
        self.client.post("/staff-admin/registry/changerequest/", {
            "action": "approve_selected", "_selected_action": [cr.pk]})
        cr.refresh_from_db()
        self.assertEqual(cr.state, "pending")
        self.assertFalse(Officer.objects.exists())
