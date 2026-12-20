from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import ActionLog, Lease, MaintenanceRequest, Property, PropertyMembership, Tenant, TenantAccount, Unit


def _platform_admin_required(view_func):
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff or hasattr(request.user, "tenant_account"):
            return HttpResponseForbidden("Platform administrator access is required.")
        return view_func(request, *args, **kwargs)
    return wrapped


def _account_role(user):
    if hasattr(user, "tenant_account"):
        return "Tenant"
    if user.is_staff:
        return "Administrator"
    return "Property Manager"


@_platform_admin_required
def console(request):
    tab = request.GET.get("tab", "overview")
    if tab not in {"overview", "accounts", "properties", "roles", "audit"}:
        tab = "overview"

    User = get_user_model()
    users = User.objects.all().order_by("username")
    if request.GET.get("q"):
        query = request.GET["q"].strip()[:100]
        users = users.filter(username__icontains=query) | users.filter(email__icontains=query)
    users = list(users[:200])
    for account in users:
        account.console_role = _account_role(account)

    properties = Property.objects.select_related("owner").annotate(
        unit_count=Count("units", distinct=True),
        member_count=Count("memberships", distinct=True),
    ).order_by("name")[:200]
    memberships = PropertyMembership.objects.select_related(
        "property", "user", "invited_by"
    ).order_by("property__name", "user__username")[:300]
    audit = ActionLog.objects.select_related("user").all()[:100]

    context = {
        "active_page": "admin_console",
        "tab": tab,
        "accounts": users,
        "properties": properties,
        "memberships": memberships,
        "audit_entries": audit,
        "account_count": User.objects.count(),
        "active_account_count": User.objects.filter(is_active=True).count(),
        "property_count": Property.objects.count(),
        "tenant_count": Tenant.objects.count(),
        "lease_count": Lease.objects.count(),
        "maintenance_count": MaintenanceRequest.objects.exclude(status=MaintenanceRequest.Status.DONE).count(),
    }
    return render(request, "admin_console.html", context)


@_platform_admin_required
@require_POST
def set_account_status(request, user_id):
    User = get_user_model()
    with transaction.atomic():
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
