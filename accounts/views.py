"""Two-step staff login: password, then a code from an authenticator app (or a backup code).

Staff without an authenticator are taken through setup on first login.
The user is only logged in (Django session) after the second step succeeds.
"""
import time

import django_otp
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth import login as auth_login
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from audit.models import record
from public.models import hash_identifier
from public.ratelimit import allow, client_ip

from . import twofactor
from .forms import CodeForm, StaffLoginForm

PENDING = "2fa_pending"
BACKEND = "django.contrib.auth.backends.ModelBackend"


def _safe_next(request, value):
    if value and url_has_allowed_host_and_scheme(value, {request.get_host()}, request.is_secure()):
        return value
    return reverse("admin:index")


def _no_store(resp):
    resp["Cache-Control"] = "no-store"
    return resp


@sensitive_post_parameters("password")
@csrf_protect
@never_cache
def staff_login(request):
    if request.user.is_authenticated and request.user.is_verified() and request.user.is_staff:
        return redirect(_safe_next(request, request.GET.get("next")))
    nxt = request.POST.get("next") or request.GET.get("next", "")
    form = StaffLoginForm(request)
    if request.method == "POST":
        username = request.POST.get("username", "")[:150]
        blocked = not allow("admin_login", hash_identifier(f"{client_ip(request)}|{username.lower()}"))
        form = StaffLoginForm(request, data=request.POST, blocked=blocked)
        if form.is_valid():
            user = form.get_user()
            request.session.cycle_key()
            request.session[PENDING] = {"uid": user.pk, "at": int(time.time()), "next": nxt}
            return redirect("staff_2fa")
        if not blocked:
            record(f"login:{username}", "auth.password_failed", data={"ip_hash": hash_identifier(client_ip(request))})
    return _no_store(render(request, "admin/login.html", {
        "form": form, "app_path": request.get_full_path(), "next": nxt,
        "site_header": f"{settings.AUTHORITY_NAME} · Officer register", "title": "Log in",
    }))


def _pending_user(request):
    data = request.session.get(PENDING)
    if not data or time.time() - data["at"] > settings.TWO_FACTOR_PENDING_SECONDS:
        request.session.pop(PENDING, None)
        return None, None
    user = get_user_model().objects.filter(pk=data["uid"], is_active=True, is_staff=True).first()
    return user, data


def _finish(request, user, device, data):
    request.session.pop(PENDING, None)
    auth_login(request, user, backend=BACKEND)
    django_otp.login(request, device)
    return _safe_next(request, data.get("next"))


@csrf_protect
@never_cache
def staff_2fa(request):
    user, data = _pending_user(request)
    if user is None:
        return redirect("staff_login")
    form = CodeForm(request.POST or None)
    ctx = {"form": form, "site_header": f"{settings.AUTHORITY_NAME} · Officer register", "username": user.username}

    if twofactor.confirmed_totp(user) is None:
        # First login: set up an authenticator app.
        device = twofactor.pending_totp(user)
        if request.method == "POST" and form.is_valid():
            if device.verify_token("".join(form.cleaned_data["code"].split())):
                device.confirmed = True
                device.save()
                codes = twofactor.new_backup_codes(user)
                record(user, "auth.2fa_enrolled", user, {"device": device.persistent_id})
                nxt = _finish(request, user, device, data)
                record(user, "auth.login", user, {"method": "authenticator", "first_login": True})
                return _no_store(render(request, "accounts/backup_codes.html",
                                        {**ctx, "codes": codes, "next": nxt, "title": "Save your backup codes"}))
            form.add_error("code", "That code is not right. Check the time on your phone is correct and try again.")
        return _no_store(render(request, "accounts/enroll.html", {
            **ctx, "title": "Set up two-step login",
            "qr_svg": twofactor.qr_svg(device), "secret": twofactor.readable_key(device)}))

    if request.method == "POST" and form.is_valid():
        if twofactor.is_throttled(user):
            form.add_error("code", "Too many wrong codes. Wait a little and try again.")
        else:
            device, method = twofactor.verify(user, form.cleaned_data["code"])
            if device is not None:
                nxt = _finish(request, user, device, data)
                extra = {}
                if method == "backup_code":
                    extra["backup_codes_left"] = device.token_set.count()
                record(user, "auth.login", user, {"method": method, **extra})
                return redirect(nxt)
            record(user, "auth.2fa_failed", user, {"ip_hash": hash_identifier(client_ip(request))})
            form.add_error("code", "That code is not right.")
    return _no_store(render(request, "accounts/verify.html", {**ctx, "title": "Enter your code"}))
