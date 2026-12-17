from django import forms

from .models import Report


class VerifyForm(forms.Form):
    service_number = forms.CharField(max_length=32, label="Service number",
                                     widget=forms.TextInput(attrs={"autocomplete": "off", "autofocus": True}))


class ReportForm(forms.ModelForm):
    class Meta:
        model = Report
        fields = ("category", "description", "service_number", "location", "incident_at",
                  "anonymous", "contact_name", "contact_phone")
        widgets = {"incident_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
                   "description": forms.Textarea(attrs={"rows": 5})}
        labels = {"anonymous": "Keep me anonymous (we will not store your name or phone)",
                  "service_number": "Service number given (if any)"}

    def clean(self):
        data = super().clean()
        if not data.get("anonymous") and not data.get("contact_phone"):
            self.add_error("contact_phone", "Give a phone number, or tick 'Keep me anonymous'.")
        return data


class ReportStatusForm(forms.Form):
    reference = forms.CharField(max_length=16, label="Reference number")
