from django.contrib import admin

from .models import MaintenanceAttachment, MaintenanceHistory, Property, Tenant


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ("name", "address", "owner")
    list_filter = ("owner",)
    search_fields = ("name", "address")


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ("company_name", "contact_name", "email", "owner")
    list_filter = ("owner",)
    search_fields = ("company_name", "contact_name", "email")


@admin.register(MaintenanceHistory)
class MaintenanceHistoryAdmin(admin.ModelAdmin):
    list_display = ("request", "from_status", "to_status", "changed_by", "created_at")
    list_filter = ("to_status", "created_at")


@admin.register(MaintenanceAttachment)
class MaintenanceAttachmentAdmin(admin.ModelAdmin):
    list_display = ("request", "uploaded_by", "created_at")
