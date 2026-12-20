from django.contrib.auth import views as auth_views
from django.urls import path

from . import views, team_views, admin_views


urlpatterns = [
    path("", views.landing, name="home"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("admin-console/", admin_views.console, name="admin_console"),
    path("admin-console/audit/export/", admin_views.export_audit_csv, name="admin_audit_export"),
    path("admin-console/accounts/<int:user_id>/", admin_views.account_detail, name="admin_account_detail"),
    path("admin-console/properties/<int:property_id>/", admin_views.property_detail, name="admin_property_detail"),
    path("admin-console/accounts/<int:user_id>/status/", admin_views.set_account_status, name="admin_account_status"),
    path("admin-console/accounts/<int:user_id>/role/", admin_views.set_account_role, name="admin_account_role"),
    path("admin-console/properties/<int:property_id>/status/", admin_views.set_property_status, name="admin_property_status"),
    path("admin-console/configuration/", admin_views.update_platform_configuration, name="admin_platform_configuration"),
    path("tenant-portal/", views.tenant_portal, name="tenant_portal"),
    path("tenants/<int:tenant_id>/link-portal/", views.link_tenant_account, name="link_tenant_account"),
    path("onboarding/", views.onboarding, name="onboarding"),
    path("documents/", views.documents, name="documents"),
    path("teams/", team_views.teams, name="teams"),
    path("teams/<int:property_id>/<int:membership_id>/remove/", team_views.remove_team_member, name="remove_team_member"),
    path("documents/<int:document_id>/download/", views.download_document, name="download_document"),
    path("audit-log/", views.audit_log, name="audit_log"),
    path("portfolio/", views.portfolio, name="portfolio"),
    path("cash-flow/", views.cash_flow, name="cash_flow"),
    path("maintenance/", views.maintenance, name="maintenance"),
    path("maintenance/<int:request_id>/status/", views.update_maintenance_status, name="update_maintenance_status"),
    path("settings/", views.settings, name="settings"),
    path("accounts/password-change/", auth_views.PasswordChangeView.as_view(template_name="password_change.html", success_url="/settings/"), name="password_change"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/read/", views.mark_notification_read, name="mark_notification_read"),
    path("notifications/read-all/", views.mark_all_notifications_read, name="mark_all_notifications_read"),
    path("notification-center/", views.notification_center, name="notification_center"),
    path("<str:kind>/<int:record_id>/edit/", views.edit_record, name="edit_record"),
    path("<str:kind>/<int:record_id>/delete/", views.delete_record, name="delete_record"),
    path("<str:kind>/", views.records, name="records"),
    path("leases/<int:lease_id>/queue-renewal/", views.queue_renewal, name="queue_renewal"),
]
