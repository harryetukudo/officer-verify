import json
import urllib.error
from datetime import timedelta
from io import BytesIO
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from . import sms
from .models import OutboundSms
from .text import lookup_text

AT_OK = {"SMSMessageData": {"Message": "Sent to 1/1 Total Cost: NGN 2.2000", "Recipients": [
    {"statusCode": 101, "number": "+2348000000000", "status": "Success", "cost": "NGN 2.2000",
     "messageId": "ATPid_abc"}]}}


def fake_response(payload):
    resp = mock.MagicMock()
    resp.read.return_value = json.dumps(payload).encode()
    resp.__enter__.return_value = resp
    return resp


class LengthTests(TestCase):
    def test_gsm_and_unicode_limits(self):
        self.assertTrue(sms.is_gsm7("CONFIRMED: Inspector Ada, AB1."))
        self.assertEqual(sms.single_sms_limit("plain"), 160)
        self.assertEqual(sms.single_sms_limit("Ọlá"), 70)
        self.assertEqual(sms.sms_length("a{b"), 4)

    def test_truncate_cuts_at_a_word(self):
        self.assertEqual(sms.truncate("one two three four", 12), "one two..")
        self.assertEqual(sms.truncate("short", 12), "short")

    def test_unicode_name_shortened_to_70(self):
        result = {"result": "confirmed", "status": "active", "status_label": "Active", "rank": "Inspector",
                  "name": "Ọlámidé Àdìgún Babátúndé", "service_number": "AB1", "station": "Ìkòyí Central",
                  "card_valid": True, "card_expires": "2027-01-01", "station_phone": "0700-111"}
        text = lookup_text(result, sms=True)
        self.assertTrue(sms.fits_one_sms(text), text)
        self.assertIn("AB1", text)
        self.assertIn("0700-111", text)


@override_settings(SMS_PROVIDER="africastalking", AT_USERNAME="police", AT_API_KEY="key-123", SMS_SENDER_ID="")
class AfricasTalkingTests(TestCase):
    def test_send_request_format(self):
        with mock.patch("urllib.request.urlopen", return_value=fake_response(AT_OK)) as urlopen:
            msg = sms.queue_reply("+2348000000000", "CONFIRMED", sender="32123")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.africastalking.com/version1/messaging")
        self.assertEqual(req.get_header("Apikey"), "key-123")
        self.assertEqual(req.get_header("Accept"), "application/json")
        from urllib.parse import parse_qs
        form = {k: v[0] for k, v in parse_qs(req.data.decode()).items()}
        self.assertEqual(form, {"username": "police", "to": "+2348000000000", "message": "CONFIRMED",
                                "from": "32123", "bulkSMSMode": "1"})
        self.assertEqual((msg.status, msg.provider_message_id, msg.cost), ("sent", "ATPid_abc", "NGN 2.2000"))

    @override_settings(AT_PREMIUM=True)
    def test_premium_reply_uses_content_host_and_link_id(self):
        with mock.patch("urllib.request.urlopen", return_value=fake_response(AT_OK)) as urlopen:
            sms.queue_reply("+2348000000000", "hi", sender="32123", link_id="L1")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.full_url, "https://content.africastalking.com/version1/messaging")
        self.assertIn("linkId=L1", req.data.decode())
        self.assertIn("bulkSMSMode=0", req.data.decode())

    @override_settings(AT_USERNAME="sandbox")
    def test_sandbox_host(self):
        self.assertEqual(sms.get_provider().url(), "https://api.sandbox.africastalking.com/version1/messaging")

    def test_network_error_is_retried_by_scheduler(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            msg = sms.queue_reply("+2348000000000", "CONFIRMED")
        self.assertEqual((msg.status, msg.attempts), ("queued", 1))
        self.assertEqual(msg.to, "+2348000000000")  # kept until sent
        OutboundSms.objects.filter(pk=msg.pk).update(next_attempt_at=timezone.now())
        with mock.patch("urllib.request.urlopen", return_value=fake_response(AT_OK)):
            self.assertEqual(sms.send_pending(), 1)
        msg.refresh_from_db()
        self.assertEqual((msg.status, msg.attempts, msg.to, msg.body), ("sent", 2, "", ""))

    def test_rejected_number_is_not_retried(self):
        bad = {"SMSMessageData": {"Message": "Sent to 0/1", "Recipients": [
            {"statusCode": 403, "number": "+234", "status": "InvalidPhoneNumber", "cost": "0", "messageId": "None"}]}}
        with mock.patch("urllib.request.urlopen", return_value=fake_response(bad)):
            msg = sms.queue_reply("+234", "x")
        self.assertEqual((msg.status, msg.to, msg.body), ("failed", "", ""))
        self.assertIn("InvalidPhoneNumber", msg.last_error)

    def test_bad_api_key_is_not_retried(self):
        err = urllib.error.HTTPError("u", 401, "Unauthorized", {}, BytesIO(b"The supplied authentication is invalid"))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            msg = sms.queue_reply("+2348000000000", "x")
        self.assertEqual(msg.status, "failed")
        self.assertIn("401", msg.last_error)

    def test_gives_up_after_retry_window(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            msg = sms.queue_reply("+2348000000000", "x")
            OutboundSms.objects.filter(pk=msg.pk).update(
                created_at=timezone.now() - timedelta(minutes=20), next_attempt_at=timezone.now())
            sms.send_pending()
        msg.refresh_from_db()
        self.assertEqual((msg.status, msg.to), ("failed", ""))

    def test_not_due_yet_is_left_alone(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            sms.queue_reply("+2348000000000", "x")
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.assertEqual(sms.send_pending(), 0)
        urlopen.assert_not_called()

    def test_delivery_status_mapping(self):
        msg = OutboundSms.objects.create(to_hash="h", provider="africastalking", status="sent",
                                         provider_message_id="ATPid_1")
        self.assertFalse(sms.record_delivery("ATPid_1", "Buffered"))
        self.assertTrue(sms.record_delivery("ATPid_1", "Failed"))
        msg.refresh_from_db()
        self.assertEqual(msg.status, "undelivered")
