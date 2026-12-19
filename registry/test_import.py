from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.testing import login_verified
from audit.models import AuditEntry, verify_chain

from . import importer, services
from .models import ChangeRequest, Officer, Station
from .tests import make_users

FUTURE = (date.today() + timedelta(days=400)).isoformat()
HEADER = "service_number,full_name,rank,station_code,card_expires,status,sensitive\n"


def csv(*lines, header=HEADER):
    return (header + "\n".join(lines) + "\n").encode()


class ParseTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        Station.objects.create(code="S2", name="Two", division="D", official_phone="0701")

    def test_valid_file(self):
        r = importer.parse(csv(f"AB 1001,Ada  Example,Inspector,s1,{FUTURE},,no",
                               "AB-1002,Bello Sample,Sergeant,S2,31/12/2030,suspended,yes"))
        self.assertTrue(r.ok, [x.errors for x in r.rows] + r.file_errors)
        a, b = r.rows
        self.assertEqual(a.changes, {"service_number": "AB1001", "full_name": "Ada Example", "rank": "Inspector",
                                     "station": "S1", "card_expires": FUTURE})
        self.assertEqual(b.changes["card_expires"], "2030-12-31")
        self.assertEqual((b.changes["status"], b.changes["is_sensitive"]), ("suspended", True))

    def test_excel_bom_and_header_aliases(self):
        data = "\ufeffService No,Name,Rank,Station\nAB1,Ada,Inspector,S1\n".encode("utf-8")
        r = importer.parse(data)
        self.assertTrue(r.ok, r.file_errors)
        self.assertIn("no card_expires", r.rows[0].warnings[0])

    def test_unknown_column_refused(self):
        r = importer.parse(csv("AB1,Ada,Inspector,S1,,,,12 Some Street",
                               header="service_number,full_name,rank,station_code,card_expires,status,sensitive,"
                                      "home_address\n"))
        self.assertFalse(r.ok)
        self.assertIn("home_address", r.file_errors[0])

    def test_missing_required_column(self):
        r = importer.parse(b"service_number,full_name\nAB1,Ada\n")
        self.assertIn("rank", r.file_errors[0])

    def test_row_problems_are_all_reported(self):
        Officer.objects.create(service_number="AB9", full_name="X", rank="Y", station=Station.objects.get(code="S1"))
        r = importer.parse(csv(
            "AB1,Ada,Inspector,S1,2030-02-30,,",       # bad date
            "AB2,,Inspector,S9,,boss,maybe",          # no name, unknown station, bad status, bad sensitive
            "ab-1,Copy,Inspector,S1,,,",              # same number as line 2 after normalising
            "AB9,Already There,Inspector,S1,,,",      # in the register
            "AB3,=HYPERLINK(\"x\"),Inspector,S1,,,",  # spreadsheet formula
        ))
        self.assertFalse(r.ok)
        errs = {row.line: " | ".join(row.errors) for row in r.rows}
        self.assertIn("not a date", errs[2])
        for text in ("full_name is empty", "'S9' is not in the register", "status 'boss'", "sensitive 'maybe'"):
            self.assertIn(text, errs[3])
        self.assertIn("also on line 2", errs[4])
        self.assertIn("already in the register", errs[5])
        self.assertIn("spreadsheet formula", errs[6])

    def test_pending_create_is_a_duplicate(self):
        clerk, _, _ = make_users()
        services.propose(clerk, ChangeRequest.Kind.CREATE, "x", changes={
            "service_number": "AB1", "full_name": "A", "rank": "B", "station": "S1"})
        r = importer.parse(csv("AB1,Ada,Inspector,S1,,,"))
        self.assertIn("pending", r.rows[0].errors[0])

    def test_expired_card_is_a_warning_not_an_error(self):
        r = importer.parse(csv("AB1,Ada,Inspector,S1,2020-01-01,,"))
        self.assertTrue(r.ok)
        self.assertIn("already expired", r.rows[0].warnings[0])

    def test_limits(self):
        self.assertIn("UTF-8", importer.parse("AB1,Ad\xe9".encode("latin-1")).file_errors[0])
        self.assertIn("empty", importer.parse(b"").file_errors[0])
        self.assertIn("No officers", importer.parse(HEADER.encode()).file_errors[0])
        many = csv(*[f"AB{i},N,R,S1,,," for i in range(importer.MAX_ROWS + 1)])
        self.assertIn("More than", importer.parse(many).file_errors[0])
        self.assertIn("larger than", importer.parse(b"x" * (importer.MAX_BYTES + 1)).file_errors[0])

    def test_unusual_rank_is_a_warning(self):
        r = importer.parse(csv(f"AB1,Ada,Sargent,S1,{FUTURE},,", f"AB2,Bo,assistant superintendent of police,S1,{FUTURE},,"))
        self.assertTrue(r.ok)
        self.assertIn("not a standard police rank", r.rows[0].warnings[0])
        self.assertEqual(r.rows[1].warnings, [])

    def test_extra_values_in_a_row(self):
        r = importer.parse(csv("AB1,Ada,Inspector,S1,,,,surprise"))
        self.assertIn("More values than columns", r.rows[0].errors[0])


class CommitTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        self.clerk, self.approver, _ = make_users()

    def test_commit_creates_pending_requests_in_one_batch(self):
        r = importer.parse(csv(f"AB1,Ada,Inspector,S1,{FUTURE},,", "AB2,Bello,Sergeant,S1,,,yes"))
        batch, n = importer.commit(self.clerk, r.rows, "pilot.csv", r.sha256)
        self.assertEqual(n, 2)
        crs = ChangeRequest.objects.filter(batch=batch)
        self.assertEqual(crs.count(), 2)
        self.assertTrue(all(c.state == "pending" and c.requested_by == self.clerk for c in crs))
        self.assertFalse(Officer.objects.exists())  # nobody is public until approved
        entry = AuditEntry.objects.get(action="import.submitted")
        self.assertEqual((entry.data["officers"], entry.data["sha256"]), (2, r.sha256))
        self.assertTrue(verify_chain()[0])
        for cr in crs:
            services.approve(cr, self.approver)
        self.assertEqual(Officer.objects.get(service_number="AB2").is_sensitive, True)

    def test_commit_rechecks_the_register(self):
        r = importer.parse(csv("AB1,Ada,Inspector,S1,,,"))
        Officer.objects.create(service_number="AB1", full_name="X", rank="Y", station=Station.objects.get(code="S1"))
        with self.assertRaises(ValueError):
            importer.commit(self.clerk, r.rows, "f.csv", r.sha256)
        self.assertFalse(ChangeRequest.objects.exists())

    def test_two_creates_for_one_number_cannot_both_be_approved(self):
        new = {"service_number": "AB1", "full_name": "A", "rank": "B", "station": "S1"}
        a = services.propose(self.clerk, ChangeRequest.Kind.CREATE, "x", changes=new)
        b = services.propose(self.clerk, ChangeRequest.Kind.CREATE, "y", changes=new)
        services.approve(a, self.approver)
        with self.assertRaisesMessage(ValidationError, "already in the register"):
            services.approve(b, self.approver)


class AdminImportTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        self.clerk, self.approver, _ = make_users()
        self.clerk.user_permissions.add(*Permission.objects.filter(
            codename__in=["add_changerequest", "view_changerequest"]))
        login_verified(self.client, self.clerk)
        self.url = "/staff-admin/registry/changerequest/import/"

    def upload(self, data):
        return self.client.post(self.url, {"file": SimpleUploadedFile("pilot.csv", data, "text/csv")})

    def test_preview_saves_nothing_then_confirm_submits(self):
        r = self.upload(csv(f"AB1,Ada Example,Inspector,S1,{FUTURE},,", "AB2,Bello Sample,Sergeant,S1,,,"))
        self.assertContains(r, "2 officers ready to submit")
        self.assertContains(r, "no card_expires")
        self.assertFalse(ChangeRequest.objects.exists())
        token = r.context["token"]
        r = self.client.post(self.url, {"action": "confirm", "token": token})
        batch = ChangeRequest.objects.first().batch
        self.assertRedirects(r, f"/staff-admin/registry/changerequest/?batch={batch}", fetch_redirect_response=False)
        self.assertEqual(ChangeRequest.objects.filter(batch=batch, state="pending").count(), 2)
        # the same preview cannot be submitted twice
        self.client.post(self.url, {"action": "confirm", "token": token})
        self.assertEqual(ChangeRequest.objects.count(), 2)

    def test_file_with_errors_cannot_be_confirmed(self):
        r = self.upload(csv("AB1,Ada,Inspector,NOPE,,,"))
        self.assertContains(r, "Nothing was saved")
        self.assertNotIn("token", r.context)
        self.client.post(self.url, {"action": "confirm", "token": "guess"})
        self.assertFalse(ChangeRequest.objects.exists())

    def test_template_download_and_link(self):
        r = self.client.get(self.url + "template.csv")
        self.assertEqual(r.content.decode().splitlines()[0], HEADER.strip())
        self.assertContains(self.client.get("/staff-admin/registry/changerequest/"), "Import officers from a file")

    def test_needs_permission(self):
        self.clerk.user_permissions.remove(Permission.objects.get(codename="add_changerequest"))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_bulk_approve_from_batch(self):
        r = self.upload(csv(*[f"AB{i},Name {i},Constable,S1,{FUTURE},," for i in range(8)]))
        self.client.post(self.url, {"action": "confirm", "token": r.context["token"]})
        self.approver.user_permissions.add(Permission.objects.get(codename="view_changerequest"))
        login_verified(self.client, self.approver)
        ids = list(ChangeRequest.objects.values_list("pk", flat=True))
        r = self.client.post("/staff-admin/registry/changerequest/",
                             {"action": "approve_selected", "_selected_action": ids}, follow=True)
        self.assertContains(r, "Approved 8 requests.")
        self.assertContains(self.client.get("/staff-admin/registry/changerequest/"), "AB3, Name 3, Constable, S1")
        self.assertEqual(Officer.objects.count(), 8)


class CommandTests(TestCase):
    def setUp(self):
        Station.objects.create(code="S1", name="One", division="D", official_phone="0700")
        self.clerk, _, _ = make_users()
        self.clerk.user_permissions.add(Permission.objects.get(codename="add_changerequest"))

    def test_check_then_submit(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "pilot.csv"
            f.write_bytes(csv(f"AB1,Ada,Inspector,S1,{FUTURE},,"))
            out = StringIO()
            call_command("import_officers", str(f), "--as", "clerk", stdout=out)
            self.assertIn("1 officers OK", out.getvalue())
            self.assertFalse(ChangeRequest.objects.exists())
            call_command("import_officers", str(f), "--as", "clerk", "--submit", stdout=out)
            self.assertEqual(ChangeRequest.objects.count(), 1)
            f.write_bytes(csv("AB2,Ada,Inspector,S9,,,"))
            with self.assertRaises(CommandError):
                call_command("import_officers", str(f), "--as", "clerk", "--submit", stdout=out, stderr=StringIO())
