from django.contrib.admin import AdminSite
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode


class SecureAdminSite(AdminSite):
    """Admin that only opens for staff who have passed the second factor in this session."""

    def has_permission(self, request):
        return super().has_permission(request) and request.user.is_verified()

    def login(self, request, extra_context=None):
        url = reverse("staff_login")
        nxt = request.GET.get("next")
        return redirect(f"{url}?{urlencode({'next': nxt})}" if nxt else url)
