from django.urls import path

from . import views

app_name = "sms_app"

urlpatterns = [
    path("", views.send_sms_view, name="send"),
]
