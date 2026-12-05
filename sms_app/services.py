"""
SMS service layer – textbee.dev.

textbee (https://textbee.dev) is an open-source SMS gateway: the textbee app on
an Android phone sends the texts through the phone's own SIM card, and your
code talks to textbee's cloud REST API:

    POST {TEXTBEE_BASE_URL}/gateway/send-sms                   submit a message
    GET  {TEXTBEE_BASE_URL}/gateway/messages?smsBatchId=...    check its status

Every request carries the API key in the `x-api-key` header.

All communication with the provider happens here, so views never call the API
directly. Every function returns an `SMSResult` instead of raising, which keeps
error handling in one place and makes the code easy to test with mocks.

IMPORTANT – submission vs. delivery:
A successful API call only means textbee *accepted* the message. It does NOT
mean the recipient received it. Only the status "delivered" (a delivery report
from the mobile network) confirms delivery, so the wording shown to users
follows that rule.
"""

import logging
from dataclasses import dataclass
from typing import Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


# textbee message statuses.
# https://textbee.dev/docs/sending-sms/delivery-status
SUBMITTED_STATUSES = {"pending", "dispatched", "sent", "unknown"}
DELIVERED_STATUSES = {"delivered"}
FAILED_STATUSES = {"failed", "delivery_failed"}

STATUS_DESCRIPTIONS = {
    "pending": "Submitted – queued by textbee, waiting to be sent to the gateway phone. "
    "Delivery not yet confirmed.",
    "dispatched": "Submitted – passed to the gateway phone for sending. Delivery not yet confirmed.",
    "sent": "Submitted – accepted by the mobile network. Delivery not yet confirmed.",
    "unknown": "Submitted – no confirmed status yet (the phone has not reported back). "
    "Delivery not yet confirmed.",
    "delivered": "Delivered – the mobile network confirmed delivery to the recipient's phone.",
    "failed": "Failed – the message could not be sent.",
    "delivery_failed": "Not delivered – the mobile network reported that delivery failed.",
}


@dataclass
class SMSResult:
    """Outcome of a request to the SMS provider."""

    ok: bool
    message_id: Optional[str] = None  # textbee smsBatchId
    status: Optional[str] = None
    error: Optional[str] = None
    error_code: Optional[int] = None  # HTTP status code when the provider rejected the request

    @property
    def delivered(self) -> bool:
        """True only when the provider reports confirmed delivery."""
        return self.status in DELIVERED_STATUSES

    @property
    def status_text(self) -> str:
        """Human-readable status. Never says 'delivered' unless it was confirmed."""
        if not self.ok:
            return self.error or "The message could not be sent."
        return describe_status(self.status)


def describe_status(status: Optional[str]) -> str:
    if not status:
        return "Submitted – waiting for a status from textbee. Delivery not yet confirmed."
    return STATUS_DESCRIPTIONS.get(
        status, f"Submitted – textbee status '{status}'. Delivery not yet confirmed."
    )


class SMSConfigurationError(Exception):
    """Raised internally when the provider settings are missing."""


class SMSProviderError(Exception):
    """Raised internally when textbee answers with an HTTP error."""

    def __init__(self, status_code: int, detail: str = ""):
        super().__init__(f"HTTP {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


# --- Low-level HTTP helpers -------------------------------------------------

def _config():
    base_url = settings.TEXTBEE_BASE_URL.rstrip("/")
    api_key = settings.TEXTBEE_API_KEY
    if not base_url or not api_key:
        raise SMSConfigurationError("TEXTBEE_API_KEY (or TEXTBEE_BASE_URL) is missing.")
    return base_url, api_key


def _error_detail(response) -> str:
    """Extract textbee's error text (it never contains our API key)."""
    try:
        data = response.json()
    except ValueError:
        return (response.text or "")[:200]
    if isinstance(data, dict):
        detail = data.get("error") or data.get("message") or ""
        if isinstance(detail, list):  # validation errors can come as a list
            detail = "; ".join(str(item) for item in detail)
        return str(detail)[:200]
    return ""


def _request(method: str, path: str, **kwargs) -> dict:
    base_url, api_key = _config()
    response = requests.request(
        method,
        f"{base_url}{path}",
        headers={"x-api-key": api_key, "Accept": "application/json"},
        timeout=settings.TEXTBEE_TIMEOUT,
        **kwargs,
    )
    if response.status_code >= 400:
        raise SMSProviderError(response.status_code, _error_detail(response))
    try:
        data = response.json()
    except ValueError:
        raise SMSProviderError(response.status_code, "textbee returned an unreadable response.")
    if not isinstance(data, dict):
        raise SMSProviderError(response.status_code, "textbee returned an unexpected response.")
    return data


# --- Error handling ---------------------------------------------------------

def _friendly_provider_error(exc: SMSProviderError) -> str:
    code = exc.status_code
    detail = f" ({exc.detail})" if exc.detail else ""
    if code == 401:
        return "textbee rejected the API key. Check TEXTBEE_API_KEY (create a new key in the textbee dashboard)."
    if code == 403:
        return f"This textbee account is not allowed to send messages{detail}."
    if code == 400:
        # e.g. no enabled device, unverified email, device offline
        return (f"textbee could not send the message{detail}. Make sure your email is verified and "
                "the gateway phone is registered, enabled and online.")
    if code == 404:
        return "textbee could not find the gateway device. Check TEXTBEE_DEVICE_ID in .env."
    if code == 429:
        return f"The textbee plan limit was reached{detail}. Wait until the limit resets and try again."
    if code >= 500:
        return "textbee had an internal problem. Please try again later."
    return f"textbee rejected the request{detail}."


def _handle_exception(exc: Exception, action: str) -> SMSResult:
    """Turn any exception into a safe SMSResult. Details go to the log only."""
    if isinstance(exc, SMSConfigurationError):
        logger.error("SMS %s failed: configuration error: %s", action, exc)
        return SMSResult(
            ok=False,
            error="The SMS service is not configured. Please set TEXTBEE_API_KEY in the "
            "environment (.env) and restart the server.",
        )
    if isinstance(exc, SMSProviderError):
        logger.warning("SMS %s rejected by textbee: HTTP %s %s", action, exc.status_code, exc.detail)
        return SMSResult(ok=False, error=_friendly_provider_error(exc), error_code=exc.status_code)
    if isinstance(exc, requests.exceptions.Timeout):
        logger.warning("SMS %s failed: textbee request timed out", action)
        return SMSResult(ok=False, error="textbee took too long to respond. Please try again.")
    if isinstance(exc, requests.exceptions.RequestException):
        logger.warning("SMS %s failed: network error: %s", action, type(exc).__name__)
        return SMSResult(
            ok=False,
            error="Could not connect to textbee. Check your internet connection and try again.",
        )
    logger.exception("Unexpected error during SMS %s", action)
    return SMSResult(ok=False, error="An unexpected error occurred while contacting textbee.")


# --- Public functions -------------------------------------------------------

def send_sms(to: str, body: str) -> SMSResult:
    """
    Submit an SMS to textbee.

    `to` must already be in E.164 format (e.g. +639171234567).
    Returns an SMSResult; never raises.
    """
    payload = {"recipients": [to], "message": body}
    if settings.TEXTBEE_DEVICE_ID:
        payload["deviceId"] = settings.TEXTBEE_DEVICE_ID
    if settings.TEXTBEE_SIM_SLOT:
        payload["simSlotIndex"] = settings.TEXTBEE_SIM_SLOT - 1  # textbee counts SIM 1 as 0

    try:
        data = _request("POST", "/gateway/send-sms", json=payload).get("data") or {}
    except Exception as exc:  # noqa: BLE001 - converted into a safe result
        return _handle_exception(exc, "send")

    batch_id = data.get("smsBatchId")
    if data.get("success") is False or not batch_id:
        logger.warning("textbee did not accept the message: %s", data)
        reason = data.get("message") or "textbee did not accept the message."
        return SMSResult(ok=False, message_id=batch_id, error=str(reason)[:200])

    logger.info("SMS submitted to textbee: batch=%s", batch_id)
    return SMSResult(ok=True, message_id=batch_id, status="pending")


def fetch_status(message_id: str) -> SMSResult:
    """
    Ask textbee for the latest status of a message that was already submitted.
    `message_id` is the smsBatchId returned by send_sms().
    Used for message status tracking. Returns an SMSResult; never raises.
    """
    try:
        data = _request(
            "GET", "/gateway/messages",
            params={"smsBatchId": message_id, "direction": "sent", "limit": 1},
        )
    except Exception as exc:  # noqa: BLE001
        return _handle_exception(exc, "status check")

    messages = data.get("data") or []
    if not messages:
        # textbee has accepted the batch but not created the message record yet.
        return SMSResult(ok=True, message_id=message_id, status="pending")

    message = messages[0]
    status = (message.get("status") or "unknown").lower()
    if status in FAILED_STATUSES:
        reason = message.get("errorMessage") or message.get("errorName") or describe_status(status)
        return SMSResult(ok=False, message_id=message_id, status=status, error=str(reason)[:200])
    return SMSResult(ok=True, message_id=message_id, status=status)
