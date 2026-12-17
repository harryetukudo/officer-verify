from django import forms
from django.contrib.auth.forms import AuthenticationForm


class StaffLoginForm(AuthenticationForm):
    """Password step. Refuses non-staff with the same message as a wrong password."""

    def __init__(self, *args, blocked=False, **kwargs):
        self.blocked = blocked
        super().__init__(*args, **kwargs)

    def clean(self):
        if self.blocked:  # over the rate limit: do not even check the password
            raise forms.ValidationError("Too many attempts. Wait 15 minutes and try again.", code="rate_limited")
        return super().clean()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not user.is_staff:
            raise self.get_invalid_login_error()


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Code", max_length=16,
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}),
    )
