import csv
import json

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import ActionLog, Lease, MaintenanceRequest, PlatformConfiguration, Property, PropertyMembership, Tenant, TenantAccount, Unit


def _platform_admin_required(view_func):
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_active or not request.user.is_staff or hasattr(request.user, "tenant_account"):
            return HttpResponseForbidden("Platform administrator access is required.")
        return view_func(request, *args, **kwargs)
    return wrapped


def _lock_active_platform_administrators(User):
    """Serialize sensitive changes to administrator accounts.

    Locking the active administrator rows in a stable order prevents two
    concurrent requests from both passing the last-admin check.
    """
    return list(
        User.objects.select_for_update()
        .filter(is_staff=True, is_active=True)
        .order_by("pk")
        .values_list("pk", flat=True)
    )



def _prepare_audit_entries(entries):
    """Attach human-readable action labels and safely escaped JSON detail text."""
    for entry in entries:
        action = (entry.action_type or "").replace(".", " · ").replace("_", " ")
        entry.display_action = action.strip().title() or "Platform activity"
        entry.display_payload = json.dumps(entry.payload_snapshot or {}, ensure_ascii=False, indent=2, sort_keys=True, default=str)
    return entries

def _account_role(user):
    if hasattr(user, "tenant_account"):
        return "Tenant"
    if user.is_staff:
        return "Administrator"
    return "Property Manager"


@_platform_admin_required
def account_detail(request, user_id):
    User = get_user_model()
    account = get_object_or_404(User.objects.select_related("tenant_account__tenant"), pk=user_id)
    account.console_role = _account_role(account)
    owned_properties = Property.objects.filter(owner=account).annotate(
        unit_count=Count("units", distinct=True),
        member_count=Count("memberships", distinct=True),
    ).order_by("name")
    memberships = PropertyMembership.objects.filter(user=account).select_related(
        "property", "invited_by"
    ).order_by("property__name")
    activity_filter = Q(user=account) | Q(payload_snapshot__target_user_id=account.pk)
    activity = _prepare_audit_entries(list(ActionLog.objects.filter(activity_filter).select_related("user").order_by("-created_at")[:20]))
    return render(request, "admin_account_detail.html", {
        "active_page": "admin_console",
        "account": account,
        "owned_properties": owned_properties,
        "memberships": memberships,
        "activity": activity,
        "activity_count": ActionLog.objects.filter(activity_filter).count(),
    })


@_platform_admin_required
def property_detail(request, property_id):
    prop = get_object_or_404(
        Property.objects.select_related("owner", "suspended_by").annotate(
            unit_count=Count("units", distinct=True),
            member_count=Count("memberships", distinct=True),
            tenant_count=Count("units__leases__tenant", distinct=True),
            lease_count=Count("units__leases", distinct=True),
        ),
        pk=property_id,
    )
    units = Unit.objects.filter(property=prop).prefetch_related(
        "leases__tenant", "maintenance_requests"
    ).order_by("unit_number")
    memberships = PropertyMembership.objects.filter(property=prop).select_related(
        "user", "invited_by"
    ).order_by("user__username")
    activity = _prepare_audit_entries(list(ActionLog.objects.filter(
        payload_snapshot__property_id=prop.pk
    ).select_related("user").order_by("-created_at")[:25]))
    return render(request, "admin_property_detail.html", {
        "active_page": "admin_console",
        "property": prop,
        "units": units,
        "memberships": memberships,
        "activity": activity,
        "activity_count": ActionLog.objects.filter(payload_snapshot__property_id=prop.pk).count(),
    })


def _audit_csv_value(value):
    """Prevent spreadsheet formulas from executing when CSVs are opened."""
    text_value = "" if value is None else str(value)
    if text_value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text_value
    return text_value


@_platform_admin_required
def export_audit_csv(request):
    """Download all audit entries matching the Admin Console audit filters."""
    queryset = ActionLog.objects.select_related("user").all()
    audit_query = request.GET.get("audit_q", "").strip()[:100]
    audit_action = request.GET.get("action", "").strip()[:80]
    date_from = parse_date(request.GET.get("date_from", "").strip())
    date_to = parse_date(request.GET.get("date_to", "").strip())

    if audit_query:
        queryset = queryset.filter(
            Q(user__username__icontains=audit_query)
            | Q(user__email__icontains=audit_query)
            | Q(action_type__icontains=audit_query)
        )
    if audit_action:
        queryset = queryset.filter(action_type=audit_action)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="stridelease-audit-{timezone.localdate():%Y%m%d}.csv"'
    )
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Timestamp", "Actor username", "Actor email", "Action type", "Details (JSON)"])
    for entry in queryset.order_by("-created_at", "-pk").iterator(chunk_size=500):
        writer.writerow([
            entry.created_at.isoformat(),
            _audit_csv_value(entry.user.get_username() if entry.user else "System"),
            _audit_csv_value(entry.user.email if entry.user else ""),
            _audit_csv_value(entry.action_type),
            _audit_csv_value(json.dumps(entry.payload_snapshot or {}, ensure_ascii=False, sort_keys=True, default=str)),
        ])
    return response


@_platform_admin_required
def console(request):
    tab = request.GET.get("tab", "overview")
    if tab not in {"overview", "accounts", "properties", "roles", "audit", "configuration", "records"}:
        tab = "overview"

    User = get_user_model()
    users = User.objects.select_related("tenant_account__tenant").all().order_by("username")
    account_query = request.GET.get("q", "").strip()[:100]
    account_role_filter = request.GET.get("role", "").strip()
    account_status_filter = request.GET.get("status", "").strip()
    if account_query:
        users = users.filter(
            Q(username__icontains=account_query) | Q(email__icontains=account_query)
        )
    if account_role_filter == "administrator":
        users = users.filter(is_staff=True).exclude(tenant_account__isnull=False)
    elif account_role_filter == "manager":
        users = users.filter(is_staff=False).exclude(tenant_account__isnull=False)
    elif account_role_filter == "tenant":
        users = users.filter(tenant_account__isnull=False)
    if account_status_filter == "active":
        users = users.filter(is_active=True)
    elif account_status_filter == "inactive":
        users = users.filter(is_active=False)
    account_paginator = Paginator(users, 25)
    account_page = account_paginator.get_page(request.GET.get("account_page", 1))
    accounts = list(account_page.object_list)
    for account in accounts:
        account.console_role = _account_role(account)

    properties_queryset = Property.objects.select_related("owner").annotate(
        unit_count=Count("units", distinct=True),
        member_count=Count("memberships", distinct=True),
        tenant_count=Count("units__leases__tenant", distinct=True),
        lease_count=Count("units__leases", distinct=True),
    ).order_by("name")
    property_query = request.GET.get("property_q", "").strip()[:100]
    property_status_filter = request.GET.get("property_status", "").strip()
    property_owner_filter = request.GET.get("property_owner", "").strip()
    if property_query:
        properties_queryset = properties_queryset.filter(
            Q(name__icontains=property_query) | Q(address__icontains=property_query)
            | Q(owner__username__icontains=property_query) | Q(owner__email__icontains=property_query)
        )
    if property_status_filter == "active":
        properties_queryset = properties_queryset.filter(is_suspended=False)
    elif property_status_filter == "suspended":
        properties_queryset = properties_queryset.filter(is_suspended=True)
    if property_owner_filter.isdigit():
        properties_queryset = properties_queryset.filter(owner_id=int(property_owner_filter))
    property_paginator = Paginator(properties_queryset, 25)
    property_page = property_paginator.get_page(request.GET.get("property_page", 1))
    properties = property_page.object_list
    memberships_queryset = PropertyMembership.objects.select_related(
        "property", "user", "invited_by"
    ).order_by("property__name", "user__username")
    membership_query = request.GET.get("membership_q", "").strip()[:100]
    membership_role_filter = request.GET.get("membership_role", "").strip()
    if membership_query:
        memberships_queryset = memberships_queryset.filter(
            Q(property__name__icontains=membership_query)
            | Q(property__address__icontains=membership_query)
            | Q(user__username__icontains=membership_query)
            | Q(user__email__icontains=membership_query)
            | Q(invited_by__username__icontains=membership_query)
        )
    if membership_role_filter in dict(PropertyMembership.Role.choices):
        memberships_queryset = memberships_queryset.filter(role=membership_role_filter)
    membership_paginator = Paginator(memberships_queryset, 25)
    membership_page = membership_paginator.get_page(request.GET.get("membership_page", 1))
    memberships = membership_page.object_list
    tenant_sort_options = {"company": "company_name", "contact": "contact_name", "email": "email", "owner": "owner__username"}
    tenant_sort = request.GET.get("tenant_sort", "company")
    if tenant_sort not in tenant_sort_options:
        tenant_sort = "company"
    tenant_records_queryset = Tenant.objects.select_related("owner").order_by(tenant_sort_options[tenant_sort], "pk")
    tenant_records_paginator = Paginator(tenant_records_queryset, 25)
    tenant_records_page = tenant_records_paginator.get_page(request.GET.get("tenant_page", 1))

    lease_sort_options = {"tenant": "tenant__company_name", "property": "unit__property__name", "status": "status", "start": "start_date", "end": "end_date", "rent": "monthly_rent"}
    lease_sort = request.GET.get("lease_sort", "start")
    if lease_sort not in lease_sort_options:
        lease_sort = "start"
    lease_records_queryset = Lease.objects.select_related(
        "tenant", "unit__property"
    ).order_by(lease_sort_options[lease_sort], "-pk")
    lease_records_paginator = Paginator(lease_records_queryset, 25)
    lease_records_page = lease_records_paginator.get_page(request.GET.get("lease_page", 1))

    maintenance_sort_options = {"issue": "issue", "property": "unit__property__name", "priority": "priority", "status": "status", "reported": "created_at"}
    maintenance_sort = request.GET.get("maintenance_sort", "reported")
    if maintenance_sort not in maintenance_sort_options:
        maintenance_sort = "reported"
    maintenance_records_queryset = MaintenanceRequest.objects.exclude(
        status=MaintenanceRequest.Status.DONE
    ).select_related("unit__property").order_by(maintenance_sort_options[maintenance_sort], "-pk")
    maintenance_records_paginator = Paginator(maintenance_records_queryset, 25)
    maintenance_records_page = maintenance_records_paginator.get_page(
        request.GET.get("maintenance_page", 1)
    )

    audit_queryset = ActionLog.objects.select_related("user").all()
    audit_query = request.GET.get("audit_q", "").strip()[:100]
    audit_action = request.GET.get("action", "").strip()[:80]
    audit_date_from = request.GET.get("date_from", "").strip()
    audit_date_to = request.GET.get("date_to", "").strip()

    if audit_query:
        audit_queryset = audit_queryset.filter(
            Q(user__username__icontains=audit_query)
            | Q(user__email__icontains=audit_query)
            | Q(action_type__icontains=audit_query)
        )
    if audit_action:
        audit_queryset = audit_queryset.filter(action_type=audit_action)

    parsed_date_from = parse_date(audit_date_from)
    parsed_date_to = parse_date(audit_date_to)
    if parsed_date_from:
        audit_queryset = audit_queryset.filter(created_at__date__gte=parsed_date_from)
    if parsed_date_to:
        audit_queryset = audit_queryset.filter(created_at__date__lte=parsed_date_to)

    audit_paginator = Paginator(audit_queryset, 25)
    audit_page = audit_paginator.get_page(request.GET.get("page", 1))
    audit_entries = _prepare_audit_entries(list(audit_page.object_list))
    recent_admin_activity = _prepare_audit_entries(list(ActionLog.objects.select_related("user").order_by("-created_at", "-pk")[:6]))

    context = {
        "active_page": "admin_console",
        "tab": tab,
        "accounts": accounts,
        "account_page": account_page,
        "account_total": account_paginator.count,
        "account_filters": {"q": account_query, "role": account_role_filter, "status": account_status_filter},
        "tenant_records": Tenant.objects.order_by("company_name")[:300],
        "tenant_records_page": tenant_records_page,
        "tenant_records_total": tenant_records_paginator.count,
        "tenant_sort": tenant_sort,
        "lease_sort": lease_sort,
        "maintenance_sort": maintenance_sort,
        "lease_records_page": lease_records_page,
        "lease_records_total": lease_records_paginator.count,
        "maintenance_records_page": maintenance_records_page,
        "maintenance_records_total": maintenance_records_paginator.count,
        "properties": properties,
        "property_page": property_page,
        "property_total": property_paginator.count,
        "property_filters": {"q": property_query, "status": property_status_filter, "owner": property_owner_filter},
        "property_owners": User.objects.filter(properties__isnull=False).distinct().order_by("username"),
        "memberships": memberships,
        "membership_page": membership_page,
        "membership_total": membership_paginator.count,
        "membership_filters": {"q": membership_query, "role": membership_role_filter},
        "membership_role_choices": PropertyMembership.Role.choices,
        "audit_entries": audit_entries,
        "recent_admin_activity": recent_admin_activity,
        "audit_page": audit_page,
        "audit_total": audit_paginator.count,
        "audit_action_types": ActionLog.objects.order_by().values_list("action_type", flat=True).distinct(),
        "audit_filters": {
            "q": audit_query,
            "action": audit_action,
            "date_from": audit_date_from,
            "date_to": audit_date_to,
        },
        "account_count": User.objects.count(),
        "active_account_count": User.objects.filter(is_active=True).count(),
        "property_count": Property.objects.count(),
        "tenant_count": Tenant.objects.count(),
        "lease_count": Lease.objects.count(),
        "maintenance_count": MaintenanceRequest.objects.exclude(status=MaintenanceRequest.Status.DONE).count(),
        "configuration": PlatformConfiguration.objects.first() or PlatformConfiguration(),
        "currency_choices": PlatformConfiguration.Currency.choices,
        "lease_duration_choices": PlatformConfiguration.LeaseDuration.choices,
        "maintenance_priority_choices": PlatformConfiguration.MaintenancePriority.choices,
    }
    return render(request, "admin_console.html", context)


@_platform_admin_required
@require_POST
def set_account_status(request, user_id):
    User = get_user_model()
    with transaction.atomic():
        _lock_active_platform_administrators(User)
        target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        action = request.POST.get("action")
        if action not in {"activate", "deactivate"}:
            messages.error(request, "Invalid account status action.")
            return redirect("admin_console")

        if target.pk == request.user.pk and action == "deactivate":
            messages.error(request, "You cannot deactivate your own administrator account.")
            return redirect(reverse("admin_console") + "?tab=accounts")

        if target.is_staff and action == "deactivate":
            active_admins = User.objects.filter(is_staff=True, is_active=True).count()
            if target.is_active and active_admins <= 1:
                messages.error(request, "The last active Administrator cannot be deactivated.")
                return redirect(reverse("admin_console") + "?tab=accounts")

        target.is_active = action == "activate"
        target.save(update_fields=["is_active"])
        ActionLog.objects.create(
            user=request.user,
            action_type=f"admin.account_{action}d",
            payload_snapshot={
                "target_user_id": target.pk,
                "target_username": target.get_username(),
                "target_role": _account_role(target),
            },
        )
    messages.success(request, f"Account {target.get_username()} {action}d.")
    return redirect(reverse("admin_console") + "?tab=accounts")


@_platform_admin_required
@require_POST
@transaction.atomic
def set_account_role(request, user_id):
    User = get_user_model()
    _lock_active_platform_administrators(User)
    target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
    role = request.POST.get("role")
    if role not in {"administrator", "manager", "tenant"}:
        messages.error(request, "Choose a valid platform role.")
        return redirect(reverse("admin_console") + "?tab=accounts")
    if target.is_superuser:
        messages.error(request, "Developer superuser accounts cannot be changed here.")
        return redirect(reverse("admin_console") + "?tab=accounts")
    if target.pk == request.user.pk and role != "administrator":
        messages.error(request, "You cannot change your own Administrator role.")
        return redirect(reverse("admin_console") + "?tab=accounts")
    old_role = _account_role(target)
    tenant_link = TenantAccount.objects.filter(user=target).first()
    tenant_id = request.POST.get("tenant_id", "").strip()
    tenant = None
    if role == "tenant":
        if target.properties.exists():
            messages.error(request, "Transfer property ownership before assigning this account as a Tenant.")
            return redirect(reverse("admin_console") + "?tab=accounts")
        if not tenant_id.isdigit():
            messages.error(request, "Select a tenant record before assigning the Tenant role.")
            return redirect(reverse("admin_console") + "?tab=accounts")
        tenant = get_object_or_404(Tenant, pk=int(tenant_id))
        if TenantAccount.objects.filter(tenant=tenant).exclude(user=target).exists():
            messages.error(request, "That tenant record is already linked to another account.")
            return redirect(reverse("admin_console") + "?tab=accounts")
        if tenant_link and tenant_link.tenant_id != tenant.pk:
            messages.error(request, "This account is already linked to a different tenant record.")
            return redirect(reverse("admin_console") + "?tab=accounts")
    if tenant_link and role != "tenant" and request.POST.get("confirm_unlink_tenant") != "on":
        messages.error(request, "Confirm tenant-account unlinking before changing this platform role.")
        return redirect(reverse("admin_console") + "?tab=accounts")
    if role != "administrator" and target.is_staff:
        active_admins = User.objects.filter(is_staff=True, is_active=True).count()
        if target.is_active and active_admins <= 1:
            messages.error(request, "The last active Administrator cannot be demoted.")
            return redirect(reverse("admin_console") + "?tab=accounts")
    with transaction.atomic():
        if role == "tenant" and not tenant_link:
            TenantAccount.objects.create(user=target, tenant=tenant)
        elif role != "tenant" and tenant_link:
            tenant_link.delete()
        if role == "tenant":
            PropertyMembership.objects.filter(user=target).delete()
        target.is_staff = role == "administrator"
        target.save(update_fields=["is_staff"])
        ActionLog.objects.create(user=request.user, action_type="admin.account_role_changed", payload_snapshot={
            "target_user_id": target.pk, "target_username": target.get_username(),
            "previous_role": old_role, "new_role": role.title(),
            "tenant_id": tenant.pk if tenant else None,
        })
    messages.success(request, f"Updated {target.get_username()} to {role.title()}.")
    return redirect(reverse("admin_console") + "?tab=accounts")


@_platform_admin_required
@require_POST
@transaction.atomic
def set_property_status(request, property_id):
    prop = get_object_or_404(Property.objects.select_for_update(), pk=property_id)
    action = request.POST.get("action")
    if action not in {"suspend", "restore"}:
        messages.error(request, "Choose a valid property action.")
        return redirect(reverse("admin_console") + "?tab=properties")
    reason = request.POST.get("reason", "").strip()[:240]
    if action == "suspend" and not reason:
        messages.error(request, "A reason is required to suspend a property.")
        return redirect(reverse("admin_console") + "?tab=properties")
    prop.is_suspended = action == "suspend"
    prop.suspension_reason = reason if action == "suspend" else ""
    prop.suspended_at = timezone.now() if action == "suspend" else None
    prop.suspended_by = request.user if action == "suspend" else None
    prop.save(update_fields=["is_suspended", "suspension_reason", "suspended_at", "suspended_by"])
    ActionLog.objects.create(user=request.user, action_type="admin.property_suspended" if action == "suspend" else "admin.property_restored", payload_snapshot={
        "property_id": prop.pk, "property_name": prop.name, "reason": reason,
    })
    status_label = "suspended" if action == "suspend" else "restored"
    messages.success(request, f"{prop.name} {status_label}.")
    return redirect(reverse("admin_console") + "?tab=properties")


@_platform_admin_required
@require_POST
@transaction.atomic
def update_platform_configuration(request):
    fields = {
        "default_currency": {value for value, _ in PlatformConfiguration.Currency.choices},
        "default_lease_duration": {value for value, _ in PlatformConfiguration.LeaseDuration.choices},
        "default_maintenance_priority": {value for value, _ in PlatformConfiguration.MaintenancePriority.choices},
    }
    values = {field: request.POST.get(field, "") for field in fields}
    if any(values[field] not in choices for field, choices in fields.items()):
        messages.error(request, "One or more configuration values are invalid.")
        return redirect(reverse("admin_console") + "?tab=configuration")
    announcement_message = request.POST.get("announcement_message", "").strip()[:240]
    announcement_enabled = request.POST.get("announcement_enabled") == "on"
    if announcement_enabled and not announcement_message:
        messages.error(request, "Enter an announcement before enabling it.")
        return redirect(reverse("admin_console") + "?tab=configuration")

    config = PlatformConfiguration.objects.first() or PlatformConfiguration()
    previous_announcement = {
        "enabled": config.announcement_enabled,
        "message": config.announcement_message,
    }
    config.default_currency = values["default_currency"]
    config.default_lease_duration = values["default_lease_duration"]
    config.default_maintenance_priority = values["default_maintenance_priority"]
    config.support_email = request.POST.get("support_email", "").strip()[:254]
    config.announcement_message = announcement_message
    config.announcement_enabled = announcement_enabled
    config.updated_by = request.user
    config.save()
    ActionLog.objects.create(user=request.user, action_type="admin.platform_configuration_updated", payload_snapshot={
        "default_currency": config.default_currency, "default_lease_duration": config.default_lease_duration,
        "default_maintenance_priority": config.default_maintenance_priority,
        "announcement_enabled": config.announcement_enabled,
        "announcement_message": config.announcement_message,
        "previous_announcement": previous_announcement,
    })
    messages.success(request, "Platform configuration saved.")
    return redirect(reverse("admin_console") + "?tab=configuration")