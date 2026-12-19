import secrets

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse

from . import importer, services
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


class ImportForm(forms.Form):
    file = forms.FileField(label="CSV file", help_text=f"Up to {importer.MAX_ROWS} officers.")


IMPORT_SESSION_KEY = "officer_import"


@admin.register(ChangeRequest)
class ChangeRequestAdmin(admin.ModelAdmin):
    form = ChangeRequestForm
    change_list_template = "admin/registry/changerequest/change_list.html"
    list_display = ("id", "kind", "who", "state", "requested_by", "requested_at", "decided_by", "batch")
    list_filter = ("state", "kind")
    search_fields = ("batch",)
    actions = ["approve_selected", "reject_selected"]

    @admin.display(description="Officer / change")
    def who(self, obj):
        c = obj.changes or {}
        if obj.kind == ChangeRequest.Kind.CREATE:
            parts = [c.get("service_number", ""), c.get("full_name", ""), c.get("rank", ""), c.get("station", "")]
            extra = [k for k in ("status", "is_sensitive") if k in c]
            text = ", ".join(p for p in parts if p)
            return text + (f" ({', '.join(f'{k}={c[k]}' for k in extra)})" if extra else "")
        changes = ", ".join(f"{k} → {v}" for k, v in c.items())
        return f"{obj.officer}" + (f": {changes}" if changes else "")

    def get_urls(self):
        urls = [
            path("import/", self.admin_site.admin_view(self.import_view), name="registry_changerequest_import"),
            path("import/template.csv", self.admin_site.admin_view(self.import_template),
                 name="registry_changerequest_import_template"),
        ]
        return urls + super().get_urls()

    def _check_import_permission(self, request):
        if not request.user.has_perm("registry.add_changerequest"):
            raise PermissionDenied

    def import_template(self, request):
        self._check_import_permission(request)
        resp = HttpResponse(importer.template_csv(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="officer-import-template.csv"'
        return resp

    def import_view(self, request):
        """Upload -> preview (nothing saved) -> confirm (one change request per officer)."""
        self._check_import_permission(request)
        context = {**self.admin_site.each_context(request), "opts": self.model._meta,
                   "title": "Import officers from a file", "columns": importer.COLUMNS,
                   "max_rows": importer.MAX_ROWS}
        form = ImportForm()
        if request.method == "POST" and request.POST.get("action") == "confirm":
            pending = request.session.get(IMPORT_SESSION_KEY)
            if not pending or not secrets.compare_digest(pending["token"], request.POST.get("token", "")):
                messages.error(request, "This preview has expired. Upload the file again.")
                return redirect("admin:registry_changerequest_import")
            rows = [importer.Row(r["line"], r["raw"]) for r in pending["rows"]]
            try:
                batch, n = importer.commit(request.user, rows, pending["filename"], pending["sha256"])
            except ValueError as e:
                messages.error(request, str(e))
                return redirect("admin:registry_changerequest_import")
            finally:
                request.session.pop(IMPORT_SESSION_KEY, None)
            messages.success(request, f"{n} officers submitted as batch {batch}. They join the register only "
                                      "after a second person approves them.")
            return redirect(reverse("admin:registry_changerequest_changelist") + f"?batch={batch}")
        if request.method == "POST":
            form = ImportForm(request.POST, request.FILES)
            if form.is_valid():
                upload = form.cleaned_data["file"]
                if upload.size > importer.MAX_BYTES:
                    result = importer.ImportResult(file_errors=["The file is larger than 2 MB."])
                else:
                    result = importer.parse(upload.read())
                context.update(result=result, filename=upload.name,
                               warning_count=sum(1 for r in result.rows if r.warnings),
                               shown_rows=result.rows[:500])
                if result.ok:
                    token = secrets.token_urlsafe(16)
                    request.session[IMPORT_SESSION_KEY] = {
                        "token": token, "filename": upload.name, "sha256": result.sha256,
                        "rows": [{"line": r.line, "raw": r.raw} for r in result.rows]}
                    context["token"] = token
                else:
                    request.session.pop(IMPORT_SESSION_KEY, None)
        context["form"] = form
        return TemplateResponse(request, "admin/registry/changerequest/import.html", context)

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
        done, failed = [], []
        for cr in queryset:
            try:
                fn(cr, request.user, **kw)
                done.append(cr)
            except (PermissionDenied, ValidationError) as e:
                failed.append(f"#{cr.pk}: {'; '.join(getattr(e, 'messages', [str(e)]))}")
        if len(done) <= 5:
            for cr in done:
                self.message_user(request, f"{verb}: {cr}")
        else:
            self.message_user(request, f"{verb} {len(done)} requests.")
        for msg in failed[:10]:
            self.message_user(request, msg, level=messages.ERROR)
        if len(failed) > 10:
            self.message_user(request, f"... and {len(failed) - 10} more could not be decided.", level=messages.ERROR)

    @admin.action(description="Approve selected (second approver)")
    def approve_selected(self, request, queryset):
        self._decide(request, queryset, services.approve, "Approved")

    @admin.action(description="Reject selected")
    def reject_selected(self, request, queryset):
        self._decide(request, queryset, services.reject, "Rejected", note="Rejected in admin")
