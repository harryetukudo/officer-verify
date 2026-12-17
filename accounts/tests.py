import time
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from audit.models import AuditEntry, verify_chain

from .testing import login_verified

ADMIN = "/staff-admin/"
LOGIN = "/staff-admin/login/"
TWOFA = "/staff-admin/2fa/"


def code_for(device, offset=0):
    return f"{totp(device.bin_key, device.step, device.t0, device.digits, device.drift + offset):06d}"


class TwoFactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("clerk", password="correct horse battery", is_staff=True,
                                             is_superuser=True)

    def password_step(self, password="correct horse battery", username="clerk", **extra):
        return self.client.post(LOGIN, {"username": username, "password": password, **extra})

    def enroll(self):
        self.password_step()
        page = self.client.get(TWOFA)
        device = TOTPDevice.objects.get(user=self.user, confirmed=False)
        resp = self.client.post(TWOFA, {"code": code_for(device)})
        return page, resp, device

    # --- the admin is closed without the second step ---
    def test_admin_redirects_anonymous_to_login(self):
        resp = self.client.get(ADMIN)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith(LOGIN))

    def test_password_only_session_is_refused(self):
        self.client.force_login(self.user)  # logged in, but no second factor
        self.assertEqual(self.client.get(ADMIN).status_code, 302)
        self.assertEqual(self.client.get(ADMIN + "registry/officer/").status_code, 302)

    def test_password_step_does_not_log_in(self):
        resp = self.password_step()
        self.assertRedirects(resp, TWOFA, fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(ADMIN).status_code, 302)

    # --- first login: setup ---
    def test_first_login_enrolment(self):
        page, resp, device = self.enroll()
        self.assertContains(page, "<svg")
        self.assertContains(page, "Set up two-step login")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "backup codes")
        self.assertIn("no-store", resp["Cache-Control"])
        device.refresh_from_db()
        self.assertTrue(device.confirmed)
        self.assertEqual(StaticToken.objects.filter(device__user=self.user).count(), 10)
        self.assertEqual(self.client.get(ADMIN).status_code, 200)
        actions = list(AuditEntry.objects.values_list("action", flat=True))
        self.assertIn("auth.2fa_enrolled", actions)
        self.assertIn("auth.login", actions)
        self.assertEqual(verify_chain(), (True, None))

    def test_enrolment_wrong_code(self):
        self.password_step()
        self.client.get(TWOFA)
        resp = self.client.post(TWOFA, {"code": "000000"})
        self.assertContains(resp, "not right")
        self.assertFalse(TOTPDevice.objects.filter(user=self.user, confirmed=True).exists())
        self.assertEqual(self.client.get(ADMIN).status_code, 302)

    def test_enrolment_reuses_same_secret_until_confirmed(self):
        self.password_step()
        self.client.get(TWOFA)
        self.client.get(TWOFA)
        self.assertEqual(TOTPDevice.objects.filter(user=self.user).count(), 1)

    # --- later logins ---
    def test_login_with_authenticator_code(self):
        _, _, device = self.enroll()
        self.client.logout()
        device.refresh_from_db()
        self.password_step(next="/staff-admin/registry/")
        resp = self.client.post(TWOFA, {"code": code_for(device, offset=1)})
        self.assertRedirects(resp, "/staff-admin/registry/", fetch_redirect_response=False)
        self.assertEqual(self.client.get(ADMIN).status_code, 200)

    def test_code_cannot_be_reused(self):
        _, _, device = self.enroll()  # used the current code
        self.client.logout()
        self.password_step()
        resp = self.client.post(TWOFA, {"code": code_for(device)})
        self.assertContains(resp, "not right")
        self.assertEqual(AuditEntry.objects.filter(action="auth.2fa_failed").count(), 1)

    def test_wrong_codes_are_throttled(self):
        _, _, device = self.enroll()
        self.client.logout()
        self.password_step()
        self.client.post(TWOFA, {"code": "111111"})
        device.refresh_from_db()
        resp = self.client.post(TWOFA, {"code": code_for(device, offset=1)})  # right code, but too soon
        self.assertContains(resp, "Too many wrong codes")
        self.assertEqual(self.client.get(ADMIN).status_code, 302)

    def test_backup_code_works_once(self):
        _, resp, _ = self.enroll()
        code = resp.context["codes"][0]
        for expected in (302, 200):
            self.client.logout()
            self.password_step()
            r = self.client.post(TWOFA, {"code": code})
            self.assertEqual(r.status_code, expected)
        self.assertContains(r, "not right")
        entry = AuditEntry.objects.filter(action="auth.login", data__method="backup_code").get()
        self.assertEqual(entry.data["backup_codes_left"], 9)

    # --- refusals ---
    def test_non_staff_refused_like_wrong_password(self):
        User.objects.create_user("citizen", password="correct horse battery")
        resp = self.password_step(username="citizen")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("2fa_pending", self.client.session)

    def test_wrong_password_audited(self):
        self.password_step(password="nope")
        self.assertTrue(AuditEntry.objects.filter(action="auth.password_failed", actor="login:clerk").exists())

    @override_settings(RATE_LIMITS={"admin_login": (3, 900)})
    def test_password_attempts_rate_limited(self):
        for _ in range(3):
            self.password_step(password="nope")
        resp = self.password_step()  # right password, but over the limit
        self.assertContains(resp, "Too many attempts")
        self.assertNotIn("2fa_pending", self.client.session)

    def test_pending_step_expires(self):
        self.password_step()
        with mock.patch("accounts.views.time.time", return_value=time.time() + 301):
            self.assertRedirects(self.client.get(TWOFA), LOGIN, fetch_redirect_response=False)

    def test_twofa_page_needs_password_first(self):
        self.assertRedirects(self.client.get(TWOFA), LOGIN, fetch_redirect_response=False)

    def test_external_next_is_ignored(self):
        _, _, device = self.enroll()
        self.client.logout()
        self.password_step(next="https://evil.example/")
        resp = self.client.post(TWOFA, {"code": code_for(device, offset=1)})
        self.assertRedirects(resp, ADMIN, fetch_redirect_response=False)

    # --- reset ---
    def test_reset_2fa_command(self):
        self.enroll()
        call_command("reset_2fa", "clerk", reason="Lost phone", by="ops lead", stdout=StringIO())
        self.assertFalse(TOTPDevice.objects.filter(user=self.user).exists())
        self.assertEqual(self.client.get(ADMIN).status_code, 302)  # session ended
        entry = AuditEntry.objects.filter(action="auth.2fa_reset").get()
        self.assertEqual(entry.data["reason"], "Lost phone")

    def test_helper_logs_in_verified(self):
        login_verified(self.client, self.user)
        self.assertEqual(self.client.get(ADMIN).status_code, 200)
