from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError

from . import services
from .models import ChangeRequest, Officer, Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "division", "official_phone")
    search_fields = ("code", "name", "division")


@admin.register(Officer)
class OfficerAdmin(admin.ModelAdmin):
    """Read-only: officers are only created or changed through change requests."""
    list_display = ("service_number", "full_name", "rank", "station", "status", "card_expires", "is_sensitive")
    list_filter = ("status", "station__division", "is_sensitive")
    search_fields = ("service_number", "full_name")
    readonly_fields = [f.name for f in Officer._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ChangeRequestForm(forms.ModelForm):
    class Meta:
        model = ChangeRequest
        fields = ("kind", "officer", "changes", "reason")

    def clean(self):
        data = super().clean()
        kind, officer = data.get("kind"), data.get("officer")
        try:
            services._clean_changes(dict(data.get("changes") or {}))
        except ValidationError as e:
            raise forms.ValidationError(e.messages)
        if kind != ChangeRequest.Kind.CREATE and officer is None:
            raise forms.ValidationError("Choose the officer this change applies to.")
        return data


@admin.register(ChangeRequest)
class ChangeRequestAdmin(admin.ModelAdmin):
    form = ChangeRequestForm
    list_display = ("id", "kind", "officer", "state", "requested_by", "requested_at", "decided_by")
    list_filter = ("state", "kind")
    actions = ["approve_selected", "reject_selected"]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in ChangeRequest._meta.fields] if obj else []

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if change:
            return
        created = services.propose(request.user, obj.kind, obj.reason, obj.officer, obj.changes)
        obj.pk, obj.state = created.pk, created.state

    def _decide(self, request, queryset, fn, verb, **kw):
        for cr in queryset:
            try:
                fn(cr, request.user, **kw)
                self.message_user(request, f"{verb}: {cr}")
            except (PermissionDenied, ValidationError) as e:
                self.message_user(request, f"#{cr.pk}: {e}", level=messages.ERROR)

    @admin.action(description="Approve selected (second approver)")
    def approve_selected(self, request, queryset):
        self._decide(request, queryset, services.approve, "Approved")

    @admin.action(description="Reject selected")
    def reject_selected(self, request, queryset):
        self._decide(request, queryset, services.reject, "Rejected", note="Rejected in admin")
