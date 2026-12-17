from django.contrib import admin

from audit.models import record

from .models import LookupLog, Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("reference", "category", "status", "service_number", "channel", "anonymous", "created_at")
    list_filter = ("status", "category", "channel", "anonymous")
    search_fields = ("reference", "service_number")
    readonly_fields = ("reference", "category", "description", "service_number", "location", "incident_at",
                       "anonymous", "contact_name", "contact_phone", "channel", "created_at", "updated_at")
    fields = readonly_fields[:-2] + ("status", "public_update", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        record(request.user, "report.updated", obj,
               {"reference": obj.reference, "status": obj.status, "changed": form.changed_data})


@admin.register(LookupLog)
class LookupLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "channel", "query", "outcome", "requester_hash")
    list_filter = ("channel", "outcome")
    search_fields = ("query", "requester_hash")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
