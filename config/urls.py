from django.conf import settings
from django.contrib import admin
from django.urls import path

from accounts import views as account_views
from ops.views import healthz
from public import views

admin.site.site_header = f"{settings.AUTHORITY_NAME} · Officer register"
admin.site.site_title = "Officer register"

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("", views.verify_page, name="verify"),
    path("v/<str:token>", views.qr_page, name="qr"),
    path("report/", views.report_page, name="report"),
    path("report/status/", views.report_status_page, name="report_status"),
    path("api/v1/info", views.api_info, name="api_info"),
    path("api/v1/verify", views.api_verify, name="api_verify"),
    path("api/v1/qr/<str:token>", views.api_qr, name="api_qr"),
    path("api/v1/reports", views.api_report_create, name="api_report_create"),
    path("api/v1/reports/<str:reference>", views.api_report_status, name="api_report_status"),
    path("gateway/sms", views.sms_webhook, name="sms_webhook"),
    path("gateway/sms/delivery", views.sms_delivery_webhook, name="sms_delivery_webhook"),
    path("gateway/ussd", views.ussd_webhook, name="ussd_webhook"),
    path(settings.ADMIN_URL + "login/", account_views.staff_login, name="staff_login"),
    path(settings.ADMIN_URL + "2fa/", account_views.staff_2fa, name="staff_2fa"),
    path(settings.ADMIN_URL, admin.site.urls),
]
