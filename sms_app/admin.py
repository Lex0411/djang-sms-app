from django.contrib import admin

# Register your models here.
from .models import SMSMessage


@admin.register(SMSMessage)
class SMSMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "to_number", "short_body", "segments", "status_label", "status", "message_id")
    list_filter = ("ok", "status", "created_at")
    search_fields = ("to_number", "body", "message_id")
    readonly_fields = (
        "to_number", "body", "segments", "ok", "message_id", "status",
        "error_message", "error_code", "created_at", "updated_at",
    )
    date_hierarchy = "created_at"

    @admin.display(description="Message")
    def short_body(self, obj):
        return obj.body if len(obj.body) <= 40 else obj.body[:37] + "..."

    @admin.display(description="Result")
    def status_label(self, obj):
        return obj.status_label

    def has_add_permission(self, request):
        # Records are created by the app when a message is sent, not by hand.
        return False
