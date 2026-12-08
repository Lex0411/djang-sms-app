from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from .forms import MAX_MESSAGE_LENGTH, SMSForm, sms_segments
from .models import SMSMessage
from .services import DELIVERED_STATUSES, FAILED_STATUSES, fetch_status, send_sms


@require_http_methods(["GET", "POST"])
def send_sms_view(request):
    """Show the SMS form (GET), validate it and submit the message to the SMS gateway (POST)."""
    if request.method == "POST":
        form = SMSForm(request.POST)
        if form.is_valid():
            to = form.cleaned_data["phone"]
            body = form.cleaned_data["message"]

            result = send_sms(to, body)

            SMSMessage.objects.create(
                to_number=to,
                body=body,
                segments=sms_segments(body),
                ok=result.ok,
                message_id=result.message_id or "",
                status=result.status or "",
                error_message=(result.error or "")[:255],
                error_code=result.error_code,
            )

            if result.ok:
                # "Submitted", not "delivered": the gateway accepting the request
                # does not prove the phone received it.
                messages.success(
                    request,
                    f"Your message to {to} was submitted to the SMS gateway. {result.status_text}",
                )
                # Post/Redirect/Get prevents re-sending when the page is refreshed.
                return redirect("sms_app:send")

            messages.error(request, f"Message not sent. {result.status_text}")
        else:
            messages.error(request, "Please fix the errors below and try again.")
    else:
        form = SMSForm()

    recent = SMSMessage.objects.all()[:5]
    return render(
        request,
        "sms_app/send_sms.html",
        {"form": form, "recent": recent, "max_length": MAX_MESSAGE_LENGTH},
    )


def history_view(request):
    """List previous sending attempts with their status."""
    qs = SMSMessage.objects.all()
    status_filter = request.GET.get("status", "")
    if status_filter == "submitted":
        qs = qs.filter(ok=True).exclude(status__in=DELIVERED_STATUSES | FAILED_STATUSES)
    elif status_filter == "delivered":
        qs = qs.filter(status__in=DELIVERED_STATUSES)
    elif status_filter == "failed":
        qs = qs.filter(Q(ok=False) | Q(status__in=FAILED_STATUSES))
    else:
        status_filter = ""

    page = Paginator(qs, 10).get_page(request.GET.get("page"))
    stats = {
        "total": SMSMessage.objects.count(),
        "submitted": SMSMessage.objects.filter(ok=True).count(),
        "delivered": SMSMessage.objects.filter(status__in=DELIVERED_STATUSES).count(),
        "failed": SMSMessage.objects.filter(Q(ok=False) | Q(status__in=FAILED_STATUSES)).count(),
    }
    return render(
        request,
        "sms_app/history.html",
        {"page": page, "stats": stats, "status_filter": status_filter},
    )


@require_POST
def refresh_status_view(request, pk):
    """Ask the SMS gateway for the latest status of one message (status tracking)."""
    sms = get_object_or_404(SMSMessage, pk=pk)
    if not sms.message_id:
        messages.error(request, "This message was never accepted by the SMS gateway, so it has no status to check.")
        return redirect("sms_app:history")

    result = fetch_status(sms.message_id)
    if result.status:
        sms.status = result.status
        if result.error:
            sms.error_message = result.error[:255]
            sms.error_code = result.error_code
        sms.save(update_fields=["status", "error_message", "error_code", "updated_at"])
        level = messages.success if result.ok else messages.warning
        level(request, f"Status for message to {sms.to_number}: {result.status_text}")
    else:
        messages.error(request, f"Could not check the status. {result.status_text}")

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("sms_app:history")
