"""
Tests for the SMS app.

The textbee API is always mocked, so these tests never send real text messages,
never need real credentials and never use the network.

Run with:  python manage.py test sms_app
"""

from unittest.mock import MagicMock, patch

import requests
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .forms import MAX_MESSAGE_LENGTH, SMSForm, sms_segments
from .models import SMSMessage
from .services import SMSResult, fetch_status, send_sms

FAKE_GATEWAY = dict(
    TEXTBEE_BASE_URL="https://api.textbee.dev/api/v1",
    TEXTBEE_API_KEY="test-secret-api-key",
    TEXTBEE_DEVICE_ID="",
    TEXTBEE_SIM_SLOT=None,
    TEXTBEE_TIMEOUT=15,
)
NO_GATEWAY = dict(FAKE_GATEWAY, TEXTBEE_API_KEY="")

VALID_PHONE = "+639171234567"


def fake_response(status_code=202, data=None):
    """A stand-in for a requests.Response from the textbee API."""
    response = MagicMock()
    response.status_code = status_code
    if data is None:
        response.json.side_effect = ValueError("no json")
        response.text = ""
    else:
        response.json.return_value = data
        response.text = str(data)
    return response


def send_ok(batch_id="batch123"):
    """textbee's 200 response to POST /gateway/send-sms."""
    return {"data": {"success": True, "message": "SMS added to queue for processing",
                     "smsBatchId": batch_id, "recipientCount": 1}}


def message_list(status="sent", **extra):
    """textbee's 200 response to GET /gateway/messages?smsBatchId=..."""
    message = {"_id": "sms1", "recipient": VALID_PHONE, "status": status, **extra}
    return {"data": [message], "meta": {"limit": 1, "hasMore": False}}


# ---------------------------------------------------------------------------
# Form validation
# ---------------------------------------------------------------------------

class SMSFormTests(SimpleTestCase):
    def form(self, phone=VALID_PHONE, message="Hello from Django!"):
        return SMSForm(data={"phone": phone, "message": message})

    def test_valid_input(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["phone"], VALID_PHONE)

    def test_phone_spaces_and_dashes_are_removed(self):
        form = self.form(phone="+63 917-123-4567")
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["phone"], VALID_PHONE)

    def test_other_country_number_is_accepted(self):
        self.assertTrue(self.form(phone="+14155552671").is_valid())

    def test_empty_phone(self):
        form = self.form(phone="")
        self.assertFalse(form.is_valid())
        self.assertIn("Please enter the recipient's phone number.", form.errors["phone"])

    def test_local_ph_format_is_rejected_with_hint(self):
        form = self.form(phone="09171234567")
        self.assertFalse(form.is_valid())
        self.assertIn("+639171234567", form.errors["phone"][0])

    def test_missing_plus_sign(self):
        self.assertFalse(self.form(phone="639171234567").is_valid())

    def test_letters_in_phone(self):
        self.assertFalse(self.form(phone="+63917ABC4567").is_valid())

    def test_too_short_phone(self):
        self.assertFalse(self.form(phone="+6391").is_valid())

    def test_bad_ph_mobile_number(self):
        # Right country code but not a 9XX mobile number / wrong length
        self.assertFalse(self.form(phone="+63212345678").is_valid())
        self.assertFalse(self.form(phone="+6391712345").is_valid())

    def test_empty_message(self):
        form = self.form(message="")
        self.assertFalse(form.is_valid())
        self.assertIn("Please enter a message.", form.errors["message"])

    def test_whitespace_only_message(self):
        self.assertFalse(self.form(message="    \n   ").is_valid())

    def test_message_at_max_length(self):
        self.assertTrue(self.form(message="a" * MAX_MESSAGE_LENGTH).is_valid())

    def test_message_too_long(self):
        form = self.form(message="a" * (MAX_MESSAGE_LENGTH + 1))
        self.assertFalse(form.is_valid())
        self.assertIn("too long", form.errors["message"][0])

    def test_windows_line_breaks_count_once(self):
        form = self.form(message="a\r\nb")
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["message"], "a\nb")


class SegmentCounterTests(SimpleTestCase):
    def test_segments(self):
        self.assertEqual(sms_segments(""), 0)
        self.assertEqual(sms_segments("a" * 160), 1)
        self.assertEqual(sms_segments("a" * 161), 2)
        self.assertEqual(sms_segments("a" * 306), 2)
        self.assertEqual(sms_segments("a" * 307), 3)

    def test_unicode_uses_smaller_segments(self):
        self.assertEqual(sms_segments("ñ" * 70), 1)       # ñ is in GSM-7
        self.assertEqual(sms_segments("😀" * 35), 1)      # emoji = 2 units each
        self.assertEqual(sms_segments("😀" * 36), 2)

    def test_extended_characters_count_double(self):
        self.assertEqual(sms_segments("€" * 80), 1)
        self.assertEqual(sms_segments("€" * 81), 2)


# ---------------------------------------------------------------------------
# textbee service layer (requests is mocked: no network, no real SMS)
# ---------------------------------------------------------------------------

@override_settings(**FAKE_GATEWAY)
@patch("sms_app.services.requests.request")
class SendSMSServiceTests(SimpleTestCase):
    def test_success_returns_submitted_not_delivered(self, mock_request):
        mock_request.return_value = fake_response(200, send_ok())

        result = send_sms(VALID_PHONE, "Hi")

        self.assertTrue(result.ok)
        self.assertEqual(result.message_id, "batch123")
        self.assertEqual(result.status, "pending")
        self.assertFalse(result.delivered)
        self.assertIn("Submitted", result.status_text)
        self.assertIn("not yet confirmed", result.status_text)
        self.assertNotIn("Delivered", result.status_text)

    def test_request_format(self, mock_request):
        mock_request.return_value = fake_response(200, send_ok())
        send_sms(VALID_PHONE, "Hi")
        mock_request.assert_called_once_with(
            "POST",
            "https://api.textbee.dev/api/v1/gateway/send-sms",
            headers={"x-api-key": "test-secret-api-key", "Accept": "application/json"},
            timeout=15,
            json={"recipients": [VALID_PHONE], "message": "Hi"},
        )

    @override_settings(TEXTBEE_DEVICE_ID="dev42", TEXTBEE_SIM_SLOT=2)
    def test_device_id_and_sim_slot(self, mock_request):
        mock_request.return_value = fake_response(200, send_ok())
        send_sms(VALID_PHONE, "Hi")
        payload = mock_request.call_args.kwargs["json"]
        self.assertEqual(payload["deviceId"], "dev42")
        self.assertEqual(payload["simSlotIndex"], 1)  # SIM 2 -> index 1

    @override_settings(**NO_GATEWAY)
    def test_missing_api_key(self, mock_request):
        with self.assertLogs("sms_app.services", level="ERROR"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("not configured", result.error)
        mock_request.assert_not_called()

    def test_wrong_api_key(self, mock_request):
        mock_request.return_value = fake_response(401, {"message": "Unauthorized"})
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertEqual(result.error_code, 401)
        self.assertIn("API key", result.error)
        # The key itself must never leak into the user-facing message.
        self.assertNotIn("test-secret-api-key", result.error)

    def test_no_enabled_device(self, mock_request):
        mock_request.return_value = fake_response(
            400, {"success": False, "error": "No enabled device found. Enable a device or pass a deviceId."}
        )
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("No enabled device", result.error)

    def test_validation_error_list(self, mock_request):
        mock_request.return_value = fake_response(400, {"message": ["recipients must be an array"]})
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertIn("recipients must be an array", result.error)

    def test_unknown_device(self, mock_request):
        mock_request.return_value = fake_response(404, {"message": "Device not found"})
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertIn("TEXTBEE_DEVICE_ID", result.error)

    def test_plan_limit_reached(self, mock_request):
        mock_request.return_value = fake_response(429, {"message": "Daily message limit reached"})
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("plan limit", result.error)

    def test_server_error(self, mock_request):
        mock_request.return_value = fake_response(500)
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("internal problem", result.error)

    def test_network_error(self, mock_request):
        mock_request.side_effect = requests.exceptions.ConnectionError()
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("Could not connect", result.error)

    def test_timeout(self, mock_request):
        mock_request.side_effect = requests.exceptions.Timeout()
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("too long", result.error)

    def test_unreadable_response(self, mock_request):
        mock_request.return_value = fake_response(200, None)
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)

    def test_not_accepted_in_body(self, mock_request):
        mock_request.return_value = fake_response(200, {"data": {"success": False, "message": "Queue full"}})
        with self.assertLogs("sms_app.services", level="WARNING"):
            result = send_sms(VALID_PHONE, "Hi")
        self.assertFalse(result.ok)
        self.assertIn("Queue full", result.error)

    def test_fetch_status_delivered(self, mock_request):
        mock_request.return_value = fake_response(200, message_list("delivered"))
        result = fetch_status("batch123")
        self.assertTrue(result.ok)
        self.assertTrue(result.delivered)
        args, kwargs = mock_request.call_args
        self.assertEqual(args, ("GET", "https://api.textbee.dev/api/v1/gateway/messages"))
        self.assertEqual(kwargs["params"]["smsBatchId"], "batch123")

    def test_fetch_status_sent_is_not_delivered(self, mock_request):
        mock_request.return_value = fake_response(200, message_list("sent"))
        result = fetch_status("batch123")
        self.assertTrue(result.ok)
        self.assertFalse(result.delivered)
        self.assertIn("not yet confirmed", result.status_text)

    def test_fetch_status_failed_shows_reason(self, mock_request):
        mock_request.return_value = fake_response(
            200, message_list("failed", errorCode="4", errorMessage="No mobile service.")
        )
        result = fetch_status("batch123")
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "failed")
        self.assertIn("No mobile service", result.error)

    def test_fetch_status_no_record_yet(self, mock_request):
        mock_request.return_value = fake_response(200, {"data": [], "meta": {}})
        result = fetch_status("batch123")
        self.assertTrue(result.ok)
        self.assertEqual(result.status, "pending")


# ---------------------------------------------------------------------------
# Views (full request/response cycle)
# ---------------------------------------------------------------------------

@override_settings(**FAKE_GATEWAY)
class SendViewTests(TestCase):
    url = reverse("sms_app:send")

    def test_form_page_loads(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Send SMS")
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, 'id="char-count"')

    @patch("sms_app.views.send_sms")
    def test_valid_submission(self, mock_send):
        mock_send.return_value = SMSResult(ok=True, message_id="batch999", status="pending")

        response = self.client.post(
            self.url, {"phone": "+63 917 123 4567", "message": "Hello"}, follow=True
        )

        mock_send.assert_called_once_with(VALID_PHONE, "Hello")
        self.assertRedirects(response, self.url)
        self.assertContains(response, "submitted to the SMS gateway")
        self.assertNotContains(response, "was delivered")

        sms = SMSMessage.objects.get()
        self.assertTrue(sms.ok)
        self.assertEqual(sms.message_id, "batch999")
        self.assertEqual(sms.status_label, "Submitted")

    @patch("sms_app.views.send_sms")
    def test_empty_phone_is_not_sent(self, mock_send):
        response = self.client.post(self.url, {"phone": "", "message": "Hello"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter the recipient")
        mock_send.assert_not_called()
        self.assertEqual(SMSMessage.objects.count(), 0)

    @patch("sms_app.views.send_sms")
    def test_empty_message_is_not_sent(self, mock_send):
        response = self.client.post(self.url, {"phone": VALID_PHONE, "message": ""})
        self.assertContains(response, "Please enter a message.")
        mock_send.assert_not_called()

    @patch("sms_app.views.send_sms")
    def test_invalid_phone_is_not_sent(self, mock_send):
        response = self.client.post(self.url, {"phone": "12345", "message": "Hi"})
        self.assertContains(response, "must start with +")
        mock_send.assert_not_called()

    @patch("sms_app.views.send_sms")
    def test_entered_values_are_kept_after_error(self, mock_send):
        response = self.client.post(self.url, {"phone": "12345", "message": "Keep me"})
        self.assertContains(response, "Keep me")

    @patch("sms_app.views.send_sms")
    def test_provider_failure_shows_error_and_is_logged_in_history(self, mock_send):
        mock_send.return_value = SMSResult(ok=False, error="Could not connect to the SMS provider.")
        response = self.client.post(self.url, {"phone": VALID_PHONE, "message": "Hi"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Message not sent.")
        self.assertContains(response, "Could not connect")
        sms = SMSMessage.objects.get()
        self.assertFalse(sms.ok)
        self.assertEqual(sms.status_label, "Failed")

    @override_settings(**NO_GATEWAY)
    def test_missing_credentials_end_to_end(self):
        with self.assertLogs("sms_app.services", level="ERROR"):
            response = self.client.post(self.url, {"phone": VALID_PHONE, "message": "Hi"})
        self.assertContains(response, "not configured")
        self.assertNotContains(response, "Traceback")

    def test_csrf_protection_is_enforced(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        response = client.post(self.url, {"phone": VALID_PHONE, "message": "Hi"})
        self.assertEqual(response.status_code, 403)


@override_settings(**FAKE_GATEWAY)
class HistoryViewTests(TestCase):
    def setUp(self):
        self.submitted = SMSMessage.objects.create(
            to_number=VALID_PHONE, body="pending one", ok=True, message_id="msg1", status="pending"
        )
        self.delivered = SMSMessage.objects.create(
            to_number=VALID_PHONE, body="delivered one", ok=True, message_id="msg2", status="delivered"
        )
        self.failed = SMSMessage.objects.create(
            to_number=VALID_PHONE, body="failed one", ok=False, error_message="Network down"
        )

    def test_history_lists_messages(self):
        response = self.client.get(reverse("sms_app:history"))
        self.assertEqual(response.status_code, 200)
        for text in ("pending one", "delivered one", "failed one", "Network down"):
            self.assertContains(response, text)

    def test_history_filter(self):
        response = self.client.get(reverse("sms_app:history"), {"status": "failed"})
        self.assertContains(response, "failed one")
        self.assertNotContains(response, "pending one")

    def test_status_labels(self):
        self.assertEqual(self.submitted.status_label, "Submitted")
        self.assertEqual(self.delivered.status_label, "Delivered")
        self.assertEqual(self.failed.status_label, "Failed")
        self.assertTrue(self.submitted.can_refresh)
        self.assertFalse(self.delivered.can_refresh)
        self.assertFalse(self.failed.can_refresh)

    @patch("sms_app.views.fetch_status")
    def test_refresh_status_updates_record(self, mock_fetch):
        mock_fetch.return_value = SMSResult(ok=True, message_id="msg1", status="delivered")
        url = reverse("sms_app:refresh_status", args=[self.submitted.pk])
        response = self.client.post(url, follow=True)
        mock_fetch.assert_called_once_with("msg1")
        self.submitted.refresh_from_db()
        self.assertEqual(self.submitted.status, "delivered")
        self.assertContains(response, "Delivered")

    def test_refresh_status_requires_post(self):
        url = reverse("sms_app:refresh_status", args=[self.submitted.pk])
        self.assertEqual(self.client.get(url).status_code, 405)

    @patch("sms_app.views.fetch_status")
    def test_refresh_ignores_external_next_url(self, mock_fetch):
        mock_fetch.return_value = SMSResult(ok=True, message_id="msg1", status="sent")
        url = reverse("sms_app:refresh_status", args=[self.submitted.pk])
        response = self.client.post(url, {"next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("sms_app:history"))


class AdminTests(TestCase):
    def test_sms_message_registered_in_admin(self):
        from django.contrib import admin
        self.assertIn(SMSMessage, admin.site._registry)
