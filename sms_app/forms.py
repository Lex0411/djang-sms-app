import re

from django import forms

# Long texts are split into several SMS parts (each one charged by the
# mobile network). This app keeps messages to a sensible length.
MAX_MESSAGE_LENGTH = 480

# E.164: "+" then country code (no leading 0) then up to 15 digits in total.
E164_PATTERN = re.compile(r"^\+[1-9]\d{7,14}$")
# Philippine mobile numbers: +63 9XX XXX XXXX
PH_MOBILE_PATTERN = re.compile(r"^\+639\d{9}$")

# Characters that fit in the GSM-7 SMS alphabet.
GSM7_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
# These also fit, but each one uses two characters of space.
GSM7_EXTENDED = set("^{}\\[~]|€\f")


def sms_encoding(text: str) -> str:
    """Return 'GSM-7' if the text fits the standard SMS alphabet, else 'UCS-2'."""
    if all(ch in GSM7_BASIC or ch in GSM7_EXTENDED for ch in text):
        return "GSM-7"
    return "UCS-2"


def sms_segments(text: str) -> int:
    """Number of SMS segments (billed parts) needed for this text."""
    if not text:
        return 0
    if sms_encoding(text) == "GSM-7":
        length = sum(2 if ch in GSM7_EXTENDED else 1 for ch in text)
        single, multi = 160, 153
    else:
        # Emoji and other characters outside the BMP count as two UTF-16 units.
        length = len(text.encode("utf-16-le")) // 2
        single, multi = 70, 67
    if length <= single:
        return 1
    return -(-length // multi)  # ceiling division


def normalize_phone(value: str) -> str:
    """Remove spaces, dashes, dots and brackets that people often type."""
    return re.sub(r"[\s\-().]", "", value or "")


class MessageField(forms.CharField):
    """CharField that turns Windows line breaks (\\r\\n) from browsers into \\n,
    so the length matches the character counter shown on the page."""

    def to_python(self, value):
        value = super().to_python(value)
        return value.replace("\r\n", "\n").replace("\r", "\n")


class SMSForm(forms.Form):
    phone = forms.CharField(
        label="Recipient phone number",
        max_length=20,
        error_messages={"required": "Please enter the recipient's phone number."},
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "+639XXXXXXXXX",
                "type": "tel",
                "autocomplete": "tel",
                "inputmode": "tel",
            }
        ),
        help_text="International format with country code, e.g. +639171234567.",
    )
    message = MessageField(
        label="Message",
        max_length=MAX_MESSAGE_LENGTH,
        strip=True,
        error_messages={
            "required": "Please enter a message.",
            "max_length": f"The message is too long. Keep it to {MAX_MESSAGE_LENGTH} characters or fewer "
            "(it currently has %(show_value)d).",
        },
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 5,
                "placeholder": "Type your message here...",
                "maxlength": MAX_MESSAGE_LENGTH,
            }
        ),
    )

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])

        if phone.startswith("00"):
            phone = "+" + phone[2:]

        if phone.startswith("09") and len(phone) == 11:
            raise forms.ValidationError(
                "Please use the international format. For example, write 09171234567 as +639171234567."
            )
        if not phone.startswith("+"):
            raise forms.ValidationError(
                "The phone number must start with + and the country code, e.g. +639171234567."
            )
        if not E164_PATTERN.match(phone):
            raise forms.ValidationError(
                "Enter a valid phone number: + followed by the country code and number "
                "(8 to 15 digits, no letters), e.g. +639171234567."
            )
        if phone.startswith("+63") and not PH_MOBILE_PATTERN.match(phone):
            raise forms.ValidationError(
                "Philippine mobile numbers must look like +639XXXXXXXXX (+63, then 9, then 9 more digits)."
            )
        return phone

    def clean_message(self):
        message = self.cleaned_data["message"]
        if not message.strip():
            raise forms.ValidationError("The message cannot be blank.")
        return message
