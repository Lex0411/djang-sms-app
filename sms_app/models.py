from django.db import models

# Create your models here.
from .services import DELIVERED_STATUSES, FAILED_STATUSES, describe_status


class SMSMessage(models.Model):
    """One attempt to send an SMS, kept for the message history page."""

    to_number = models.CharField("recipient", max_length=20)
    body = models.TextField("message")
    segments = models.PositiveSmallIntegerField(default=1)

    # Result from the SMS provider (SMS Gateway for Android)
    ok = models.BooleanField("submitted", default=False)
    message_id = models.CharField("provider message ID", max_length=64, blank=True)
    status = models.CharField("provider status", max_length=20, blank=True)
    error_message = models.CharField(max_length=255, blank=True)
    error_code = models.IntegerField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "SMS message"
        verbose_name_plural = "SMS messages"

    def __str__(self):
        return f"To {self.to_number} at {self.created_at:%Y-%m-%d %H:%M} ({self.status_label})"

    @property
    def is_delivered(self):
        return self.status in DELIVERED_STATUSES

    @property
    def is_failed(self):
        return not self.ok or self.status in FAILED_STATUSES

    @property
    def status_label(self):
        """Short label for badges. 'Delivered' only when the provider confirmed it."""
        if self.is_delivered:
            return "Delivered"
        if self.is_failed:
            return "Failed" if not self.status else self.status.capitalize()
        return "Submitted"

    @property
    def status_badge(self):
        if self.is_delivered:
            return "success"
        if self.is_failed:
            return "danger"
        return "info"

    @property
    def status_description(self):
        if not self.ok and not self.status:
            return self.error_message or "Not sent."
        return describe_status(self.status)

    @property
    def can_refresh(self):
        """Status can be re-checked if the provider accepted it and it's not final yet."""
        return bool(self.message_id) and not self.is_delivered and self.status not in FAILED_STATUSES
