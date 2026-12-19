from datetime import date, timedelta

from django.core.cache import cache
from django.test import TestCase, override_settings

from registry.models import Officer, Station

from . import sms, tokens
from .models import LookupLog, OutboundSms, Report

GW = {"HTTP_X_GATEWAY_SECRET": "gw-secret"}
PRIVATE_MARKERS = ["secret note", "is_sensitive", "private_notes", "public_id", "card_serial"]


@override_settings(GATEWAY_SHARED_SECRET="gw-secret")
class PublicTests(TestCase):
    def setUp(self):
        cache.clear()
        st = Station.objects.create(code="S1", name="Central", division="Div 1", official_phone="0700-111")
        exp = date.today() + timedelta(days=100)
        self.active = Officer.objects.create(service_number="AB1", full_name="Ada Example", rank="Inspector",
                                             station=st, card_expires=exp, private_notes="secret note")
        self.suspended = Officer.objects.create(service_number="AB2", full_name="Sus Pended", rank="Cpl",
                                                station=st, card_expires=exp, status="suspended")
        self.covert = Officer.objects.create(service_number="AB3", full_name="Covert Person", rank="ASP",
                                             station=st, card_expires=exp, is_sensitive=True)

    # --- lookup ---
    def test_confirmed_lookup_shows_only_allowlisted_fields(self):
        r = self.client.get("/api/v1/verify", {"service_number": "ab-1"}).json()
        self.assertEqual(r["result"], "confirmed")
        self.assertEqual(set(r), {"result", "name", "service_number", "rank", "station", "division",
                                  "station_phone", "status", "status_label", "card_valid", "card_expires"})
        self.assertTrue(r["card_valid"])
        body = self.client.get("/api/v1/verify", {"service_number": "AB1"}).content.decode()
        for marker in PRIVATE_MARKERS:
            self.assertNotIn(marker, body)

    def test_suspended_officer_shown_with_invalid_card(self):
        r = self.client.get("/api/v1/verify", {"service_number": "AB2"}).json()
        self.assertEqual(r["status"], "suspended")
        self.assertFalse(r["card_valid"])

    def test_sensitive_officer_indistinguishable_from_unknown(self):
        covert = self.client.get("/api/v1/verify", {"service_number": "AB3"}).json()
        unknown = self.client.get("/api/v1/verify", {"service_number": "ZZ999"}).json()
        self.assertEqual(covert, unknown)
        self.assertEqual(covert["result"], "unconfirmed")

    def test_no_partial_matching(self):
        self.assertEqual(self.client.get("/api/v1/verify", {"service_number": "AB"}).json()["result"], "unconfirmed")

    @override_settings(PUBLIC_SHOW_PHOTO=False)
    def test_photo_hidden_by_default(self):
        Officer.objects.filter(pk=self.active.pk).update(photo="/media/x.jpg")
        self.assertNotIn("photo", self.client.get("/api/v1/verify", {"service_number": "AB1"}).json())

    @override_settings(PUBLIC_SHOW_PHOTO=True)
    def test_photo_shown_when_policy_allows(self):
        Officer.objects.filter(pk=self.active.pk).update(photo="/media/x.jpg")
        self.assertEqual(self.client.get("/api/v1/verify", {"service_number": "AB1"}).json()["photo"], "/media/x.jpg")

    @override_settings(RATE_LIMITS={"lookup_api": (3, 600)})
    def test_rate_limit(self):
        results = [self.client.get("/api/v1/verify", {"service_number": "AB1"}).json()["result"] for _ in range(4)]
        self.assertEqual(results, ["confirmed"] * 3 + ["rate_limited"])
        self.assertEqual(LookupLog.objects.filter(outcome="rate_limited").count(), 1)

    def test_lookup_log_does_not_store_raw_ip(self):
        self.client.get("/api/v1/verify", {"service_number": "AB1"}, REMOTE_ADDR="10.1.2.3")
        log = LookupLog.objects.get()
        self.assertNotIn("10.1.2.3", log.requester_hash)
        self.assertEqual(len(log.requester_hash), 64)

    def test_head_requests_work_for_uptime_monitors(self):
        self.assertEqual(self.client.head("/").status_code, 200)

    def test_web_page(self):
        resp = self.client.post("/", {"service_number": "AB1"})
        self.assertContains(resp, "Registered officer")
        self.assertContains(resp, "0700-111")
        self.assertEqual(resp["Cache-Control"], "no-store")
        self.assertContains(self.client.post("/", {"service_number": "AB3"}), "Not confirmed")

    def test_info_endpoint(self):
        r = self.client.get("/api/v1/info").json()
        self.assertIn("control_room_phone", r)
        self.assertIn({"value": "impersonation", "label": "Someone pretending to be police"}, r["report_categories"])

    # --- QR ---
    def test_qr_valid(self):
        t = tokens.issue(self.active)
        self.assertEqual(self.client.get(f"/api/v1/qr/{t}").json()["name"], "Ada Example")
        self.assertContains(self.client.get(f"/v/{t}"), "genuine QR")

    def test_qr_tampered(self):
        t = tokens.issue(self.active)
        bad = t[:-2] + ("aa" if not t.endswith("aa") else "bb")
        self.assertEqual(self.client.get(f"/api/v1/qr/{bad}").json()["result"], "unconfirmed")

    def test_qr_revoked_by_card_reissue(self):
        t = tokens.issue(self.active)
        Officer.objects.filter(pk=self.active.pk).update(card_serial=2)
        self.assertEqual(self.client.get(f"/api/v1/qr/{t}").json()["result"], "unconfirmed")

    def test_qr_expires_with_card(self):
        Officer.objects.filter(pk=self.active.pk).update(card_expires=date.today() - timedelta(days=1))
        self.active.refresh_from_db()
        t = tokens.issue(self.active)
        self.assertEqual(self.client.get(f"/api/v1/qr/{t}").json()["result"], "unconfirmed")

    def test_qr_for_sensitive_officer_not_confirmed(self):
        t = tokens.issue(self.covert)
        self.assertEqual(self.client.get(f"/api/v1/qr/{t}").json()["result"], "unconfirmed")

    # --- reports ---
    def test_anonymous_report_strips_contact(self):
        r = self.client.post("/api/v1/reports", {"category": "impersonation", "description": "Fake checkpoint",
                                                 "contact_phone": "0803", "anonymous": True},
                             content_type="application/json")
        self.assertEqual(r.status_code, 201)
        rep = Report.objects.get(reference=r.json()["reference"])
        self.assertEqual(rep.contact_phone, "")
        status = self.client.get(f"/api/v1/reports/{rep.reference.lower()}").json()
        self.assertEqual(status["status"], "received")

    def test_named_report_requires_phone(self):
        r = self.client.post("/api/v1/reports", {"category": "misconduct", "description": "x", "anonymous": False},
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_web_report_flow(self):
        resp = self.client.post("/report/", {"category": "extortion", "description": "Asked for money",
                                             "anonymous": "on"})
        rep = Report.objects.get()
        self.assertContains(resp, rep.reference)
        self.assertContains(self.client.post("/report/status/", {"reference": rep.reference}), "Received")

    # --- SMS / USSD ---
    def test_gateway_requires_secret(self):
        self.assertEqual(self.client.post("/gateway/sms", {"from": "1", "text": "AB1"}).status_code, 403)
        with self.settings(GATEWAY_SHARED_SECRET=""):
            self.assertEqual(self.client.post("/gateway/sms", {"from": "1", "text": "AB1"}, **GW).status_code, 403)

    def sms(self, text, **extra):
        sms.CONSOLE_OUTBOX.clear()
        r = self.client.post("/gateway/sms", {"from": "+234800", "text": text, **extra}, **GW)
        self.assertEqual(r.status_code, 200)
        return sms.CONSOLE_OUTBOX[-1]["body"] if sms.CONSOLE_OUTBOX else None

    def test_sms_verify(self):
        self.assertTrue(self.sms("verify ab1").startswith("CONFIRMED: Inspector Ada Example"))
        self.assertIn("SUSPENDED", self.sms("AB2"))
        self.assertTrue(self.sms("AB3").startswith("NOT CONFIRMED"))
        self.assertEqual(sms.CONSOLE_OUTBOX[-1]["to"], "+234800")

    def test_sms_reply_forgets_number_and_text_once_sent(self):
        self.sms("AB1")
        msg = OutboundSms.objects.get()
        self.assertEqual(msg.status, "sent")
        self.assertEqual((msg.to, msg.body), ("", ""))
        self.assertTrue(msg.provider_message_id)
        self.assertEqual(len(msg.to_hash), 64)

    def test_sms_secret_in_query_string(self):
        r = self.client.post("/gateway/sms?key=gw-secret", {"from": "+234800", "text": "AB1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.post("/gateway/sms?key=wrong", {"from": "+2", "text": "AB1"}).status_code, 403)

    def test_sms_retried_callback_is_answered_once(self):
        self.assertIsNotNone(self.sms("AB1", id="ATXid_1"))
        self.assertIsNone(self.sms("AB1", id="ATXid_1"))
        self.assertIsNotNone(self.sms("AB1", id="ATXid_2"))
        self.assertEqual(OutboundSms.objects.count(), 2)

    def test_sms_reply_goes_from_the_number_texted_with_link_id(self):
        self.sms("AB1", to="32123", linkId="link-9")
        self.assertEqual(sms.CONSOLE_OUTBOX[-1]["sender"], "32123")
        self.assertEqual(sms.CONSOLE_OUTBOX[-1]["link_id"], "link-9")
        with self.settings(SMS_SENDER_ID="POLICE"):
            self.sms("AB1", to="32123")
        self.assertEqual(sms.CONSOLE_OUTBOX[-1]["sender"], "POLICE")

    def test_expired_card_is_a_warning_not_a_tick(self):
        self.active.card_expires = date.today() - timedelta(days=3)
        self.active.save()
        html = self.client.post("/", {"service_number": "AB1"}).content.decode()
        self.assertIn("ID card not valid", html)
        self.assertNotIn("✓ Registered officer", html)
        self.assertIn('class="result warn"', html)
        reply = self.sms("AB1")
        self.assertTrue(reply.startswith("WARNING: ID card NOT valid"), reply)
        self.assertNotIn("CONFIRMED", reply)
        self.assertLessEqual(len(reply), 160)

    def test_valid_card_keeps_the_tick(self):
        html = self.client.post("/", {"service_number": "AB1"}).content.decode()
        self.assertIn("✓ Registered officer", html)
        self.assertIn('class="result ok"', html)

    def test_sms_long_name_still_fits_one_message(self):
        self.active.full_name = "Oluwaseun Chukwuemeka Adebayo-Okonkwo Ibrahim"
        self.active.rank = "Assistant Superintendent of Police"
        self.active.save()
        self.active.station.name = "Ikeja Divisional Headquarters Area Command"
        self.active.station.save()
        reply = self.sms("AB1")
        self.assertLessEqual(len(reply), 160)
        self.assertTrue(reply.startswith("CONFIRMED"))
        self.assertIn("AB1", reply)
        self.assertIn("0700-111", reply)

    def test_sms_delivery_report(self):
        self.sms("AB1")
        msg = OutboundSms.objects.get()
        r = self.client.post("/gateway/sms/delivery?key=gw-secret", {"id": msg.provider_message_id,
                                                                     "status": "Success"})
        self.assertEqual(r.status_code, 200)
        msg.refresh_from_db()
        self.assertEqual(msg.status, "delivered")
        self.assertEqual(self.client.post("/gateway/sms/delivery", {"id": "x", "status": "Success"}).status_code,
                         403)

    def test_ussd_verify(self):
        menu = self.client.post("/gateway/ussd", {"phoneNumber": "+234800", "text": ""}, **GW).content.decode()
        self.assertTrue(menu.startswith("CON "))
        out = self.client.post("/gateway/ussd", {"phoneNumber": "+234800", "text": "1*AB1"}, **GW).content.decode()
        self.assertTrue(out.startswith("END CONFIRMED"))

    def test_ussd_screens_are_short_enough(self):
        self.active.full_name = "Oluwaseun Chukwuemeka Adebayo-Okonkwo Ibrahim Abdullahi Nwachukwu"
        self.active.save()
        out = self.client.post("/gateway/ussd", {"phoneNumber": "+234800", "text": "1*AB1"}, **GW).content.decode()
        self.assertLessEqual(len(out) - len("END "), 182)

    def test_ussd_report_then_status(self):
        post = lambda text: self.client.post("/gateway/ussd", {"phoneNumber": "+234800", "text": text},
                                             **GW).content.decode()
        self.assertTrue(post("2*1*Fake police at junction").startswith("CON"))
        out = post("2*1*Fake police at junction*1")
        rep = Report.objects.get()
        self.assertIn(rep.reference, out)
        self.assertTrue(rep.anonymous)
        self.assertEqual(rep.contact_phone, "")
        self.assertIn("Received", post(f"3*{rep.reference}"))

    def test_ussd_report_with_callback_keeps_phone(self):
        self.client.post("/gateway/ussd", {"phoneNumber": "+234800", "text": "2*2*Bribe*2"}, **GW)
        self.assertEqual(Report.objects.get().contact_phone, "+234800")
