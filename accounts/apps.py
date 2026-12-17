from django.apps import AppConfig
from django.contrib.admin.apps import AdminConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"


class SecureAdminConfig(AdminConfig):
    """Replaces django.contrib.admin so every model registers on the 2FA-protected site."""
    default_site = "accounts.admin_site.SecureAdminSite"
