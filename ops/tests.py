import json
from io import StringIO
from unittest import mock

from django.core.checks import run_checks
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings

from audit.models import AuditEntry, record
from public.ratelimit import client_ip

REDIS = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": "redis://x:6379/0"}}
LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
PG = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": "x"}}


class HealthTests(TestCase):
    def test_healthy(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "db": "ok", "cache": "ok"})

    def test_cache_down_is_503(self):
        with mock.patch("ops.views.cache.set", side_effect=ConnectionError), self.assertLogs("django.request"):
            r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["cache"], "down")


class DeployCheckTests(TestCase):
    def ids(self):
        return {m.id for m in run_checks(include_deployment_checks=True) if m.id.startswith("ops.")}

    @override_settings(DEBUG=False, CACHES=LOCMEM)
    def test_missing_redis_is_an_error(self):
        self.assertIn("ops.E001", self.ids())

    @override_settings(DEBUG=False, CACHES=REDIS, DATABASES=PG, IDENTIFIER_HASH_SALT="salt", ADMIN_URL="x-9/",
                       GATEWAY_SHARED_SECRET="s", DB_APP_ROLE="verify_app", AUDIT_ANCHOR_WEBHOOK="https://a",
                       SMS_PROVIDER="africastalking", AT_USERNAME="police", AT_API_KEY="k")
    def test_complete_production_settings_pass(self):
        self.assertEqual(self.ids(), set())

    @override_settings(DEBUG=False, SMS_PROVIDER="console")
    def test_console_sms_is_flagged(self):
        self.assertIn("ops.W006", self.ids())

    @override_settings(DEBUG=False, SMS_PROVIDER="africastalking", AT_USERNAME="", AT_API_KEY="")
    def test_africastalking_without_key_is_an_error(self):
        self.assertIn("ops.E003", self.ids())

    @override_settings(DEBUG=False, SMS_PROVIDER="africastalking", AT_USERNAME="sandbox", AT_API_KEY="k")
    def test_sandbox_is_flagged(self):
        self.assertIn("ops.W007", self.ids())

    @override_settings(DEBUG=False, SMS_PROVIDER="twillio")
    def test_unknown_provider_is_an_error(self):
        self.assertIn("ops.E004", self.ids())

    @override_settings(DEBUG=True, CACHES=LOCMEM)
    def test_debug_is_not_checked(self):
        self.assertEqual(self.ids(), set())


class AnchorTests(TestCase):
    def test_anchor_without_webhook_logs_head(self):
        e = record("alice", "x.one")
        out = StringIO()
        with self.assertLogs("ops.audit"):
            call_command("anchor_audit_chain", stdout=out)
        anchor = json.loads(out.getvalue())
        self.assertEqual((anchor["seq"], anchor["hash"]), (e.seq, e.hash))

    @override_settings(AUDIT_ANCHOR_WEBHOOK="https://anchor.example/hook")
    def test_anchor_posts_to_webhook(self):
        e = record("alice", "x.one")
        resp = mock.MagicMock(status=200)
        resp.__enter__.return_value = resp
        with mock.patch("urllib.request.urlopen", return_value=resp) as urlopen, self.assertLogs("ops.audit"):
            call_command("anchor_audit_chain", stdout=StringIO())
        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, "https://anchor.example/hook")
        self.assertEqual(json.loads(req.data)["hash"], e.hash)

    @override_settings(AUDIT_ANCHOR_WEBHOOK="https://anchor.example/hook")
    def test_broken_chain_is_not_anchored(self):
        record("a", "1")
        second = record("a", "2")
        from django.db import connection
        if connection.vendor == "postgresql":
            self.skipTest("the database trigger prevents tampering on PostgreSQL")
        AuditEntry.objects.filter(pk=second.pk).update(actor="mallory")
        with mock.patch("urllib.request.urlopen") as urlopen, self.assertRaises(CommandError), \
                self.assertLogs("ops.audit", "ERROR"):
            call_command("anchor_audit_chain", stdout=StringIO())
        urlopen.assert_not_called()

    @override_settings(AUDIT_ANCHOR_WEBHOOK="https://anchor.example/hook")
    def test_unreachable_webhook_fails_loudly(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("timeout")), self.assertRaises(CommandError), \
                self.assertLogs("ops.audit", "ERROR"):
            call_command("anchor_audit_chain", stdout=StringIO())


class SchedulerTests(TestCase):
    def test_once_runs_all_jobs(self):
        with mock.patch("ops.management.commands.run_scheduler.call_command") as cc:
            call_command("run_scheduler", once=True)
        self.assertEqual([c.args[0] for c in cc.call_args_list],
                         ["send_pending_sms", "purge_lookup_logs", "clearsessions", "anchor_audit_chain"])

    def test_one_failing_job_does_not_stop_the_others_but_fails_the_run(self):
        def fake(name, *a, **k):
            if name == "purge_lookup_logs":
                raise RuntimeError("boom")
        with mock.patch("ops.management.commands.run_scheduler.call_command", side_effect=fake) as cc, \
                self.assertRaises(SystemExit), self.assertLogs("ops.scheduler", "ERROR"):
            call_command("run_scheduler", once=True)
        self.assertEqual(cc.call_count, 4)


class ClientIpTests(TestCase):
    @override_settings(TRUST_X_FORWARDED_FOR=True)
    def test_uses_the_entry_added_by_our_proxy(self):
        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="1.2.3.4, 9.9.9.9", REMOTE_ADDR="172.18.0.5")
        self.assertEqual(client_ip(req), "9.9.9.9")

    @override_settings(TRUST_X_FORWARDED_FOR=False)
    def test_ignores_header_when_not_behind_a_trusted_proxy(self):
        req = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="1.2.3.4", REMOTE_ADDR="172.18.0.5")
        self.assertEqual(client_ip(req), "172.18.0.5")
