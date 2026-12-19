from django.db import DatabaseError, connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from .models import AppendOnlyError, AuditEntry, record, verify_chain


class AuditChainTests(TestCase):
    def test_chain_links_and_verifies(self):
        a = record("alice", "x.one", data={"n": 1}, object_type="T", object_id="1")
        b = record("bob", "x.two", data={"n": 2}, object_type="T", object_id="2")
        self.assertEqual(b.prev_hash, a.hash)
        self.assertEqual(verify_chain(), (True, None))

    def test_model_refuses_edit_and_delete(self):
        e = record("alice", "x.one")
        e.action = "tampered"
        with self.assertRaises(AppendOnlyError):
            e.save()
        with self.assertRaises(AppendOnlyError):
            e.delete()

    def test_tampering_behind_the_apps_back_is_detected(self):
        record("alice", "x.one", data={"amount": 1})
        second = record("alice", "x.two", data={"amount": 2})
        record("alice", "x.three")
        if connection.vendor == "postgresql":  # the database trigger refuses the edit outright
            with self.assertRaises(DatabaseError), transaction.atomic():
                AuditEntry.objects.filter(pk=second.pk).update(data={"amount": 999})
            return
        AuditEntry.objects.filter(pk=second.pk).update(data={"amount": 999})  # raw SQL-level edit
        self.assertEqual(verify_chain(), (False, second.seq))

    def test_deleted_row_is_detected(self):
        record("a", "1"); mid = record("a", "2"); record("a", "3")
        if connection.vendor == "postgresql":
            with self.assertRaises(DatabaseError), transaction.atomic():
                AuditEntry.objects.filter(pk=mid.pk)._raw_delete(AuditEntry.objects.db)
            return
        AuditEntry.objects.filter(pk=mid.pk)._raw_delete(AuditEntry.objects.db)
        self.assertEqual(verify_chain(), (False, 3))

    def test_writing_needs_no_update_permission(self):
        # The production app role may only SELECT and INSERT on this table, and
        # SELECT ... FOR UPDATE requires UPDATE permission on PostgreSQL.
        record("a", "warm-up")
        with CaptureQueriesContext(connection) as ctx:
            record("a", "x")
        sql = " ".join(q["sql"].upper() for q in ctx.captured_queries)
        self.assertNotIn("FOR UPDATE", sql)
        self.assertNotIn("UPDATE ", sql.replace("FOR UPDATE", ""))
        self.assertNotIn("DELETE", sql)

