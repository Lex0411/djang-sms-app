from django.contrib import messages
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .services import send_sms


@require_http_methods(["GET", "POST"])
def send_sms_view(request):
    """Show the SMS form (GET) and submit the message to the SMS gateway (POST)."""
    phone = ""
    body = ""

    if request.method == "POST":
        phone = request.POST.get("phone", "").strip()
        body = request.POST.get("message", "").strip()

        if not phone or not body:
            messages.error(request, "Please enter both a recipient phone number and a message.")
        else:
            result = send_sms(phone, body)
            if result.ok:
                # Wording says "submitted", not "delivered" (see services.py).
                messages.success(request, f"{result.status_text} (Message ID: {result.message_id})")
                return redirect("sms_app:send")  # Post/Redirect/Get: avoids double sends on refresh
            messages.error(request, result.status_text)

    return render(request, "sms_app/send_sms.html", {"phone": phone, "body": body})
