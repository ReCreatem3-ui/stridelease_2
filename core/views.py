from datetime import timedelta
from pathlib import Path
import json
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.views import LoginView
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.conf import settings as django_settings
from django.http import FileResponse, HttpResponse, JsonResponse
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .auth_forms import SignUpForm
from .dsa import LeaseExpiryTree, PaymentHistory, RenewalQueue
from .forms import DocumentForm, ExpenseForm, LeaseForm, MaintenanceRequestForm, PaymentForm, PropertyForm, TenantForm, UnitForm
from .models import ActionLog, Document, Expense, Lease, MaintenanceAttachment, MaintenanceHistory, MaintenanceRequest, NotificationReadState, Payment, PlatformConfiguration, Property, PropertyMembership, RenewalNotice, Tenant, TenantAccount, Unit, UserPreference
from .permissions import accessible_properties, can_change_property, manager_account_required
from .templatetags.currency_tags import money as format_money

RECORD_CONFIG = {
    "properties": ("Properties", Property, PropertyForm, "property"),
    "units": ("Units", Unit, UnitForm, "unit"),
    "tenants": ("Tenants", Tenant, TenantForm, "tenant"),
    "leases": ("Leases", Lease, LeaseForm, "lease"),
    "payments": ("Payments", Payment, PaymentForm, "payment"),
}


def landing(request):
    """Show the public landing page to visitors and the app to signed-in users."""
    if request.user.is_authenticated:
        return redirect("tenant_portal" if hasattr(request.user, "tenant_account") else "dashboard")
    return render(request, "landing.html")


def owned_records(kind, user):
    properties = accessible_properties(user)
    return {
        'properties': properties,
        'units': Unit.objects.filter(property__in=properties),
        'tenants': Tenant.objects.all() if user.is_staff else Tenant.objects.filter(Q(owner=user) | Q(leases__unit__property__in=properties)).distinct(),
        'leases': Lease.objects.filter(unit__property__in=properties),
        'payments': Payment.objects.filter(lease__unit__property__in=properties),
    }[kind]


def sign_up(request):
    if request.user.is_authenticated:
        return redirect("tenant_portal" if hasattr(request.user, "tenant_account") else "dashboard")
    form = SignUpForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        platform_config = PlatformConfiguration.objects.first()
        UserPreference.objects.get_or_create(
            user=user,
            defaults={
                "currency": platform_config.default_currency if platform_config else UserPreference.Currency.PHP,
                "default_lease_duration": (
                    platform_config.default_lease_duration
                    if platform_config
                    else UserPreference.LeaseDuration.TWELVE
                ),
                "default_maintenance_priority": (
                    platform_config.default_maintenance_priority
                    if platform_config
                    else UserPreference.MaintenancePriority.NORMAL
                ),
            },
        )
        login(request, user)
        messages.success(request, "Your account is ready. Welcome to Stridelease!")
        return redirect("dashboard")
    return render(request, "signup.html", {"form": form})


@login_required
def dashboard(request):
    if hasattr(request.user, "tenant_account"):
        return redirect("tenant_portal")

    if request.user.is_staff:
        UserPreference.objects.get_or_create(user=request.user)
        today = timezone.localdate()
        active_leases = Lease.objects.filter(
            status__in=[Lease.Status.ACTIVE, Lease.Status.EXPIRING_SOON],
            end_date__gte=today,
        )
        month_collected = Payment.objects.filter(
            payment_date__year=today.year,
            payment_date__month=today.month,
            status=Payment.Status.PAID,
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        expected_rent = active_leases.aggregate(total=Sum("monthly_rent"))["total"] or Decimal("0.00")
        unit_count = Unit.objects.count()
        occupied_count = active_leases.values("unit_id").distinct().count()
        context = {
            "active_page": "dashboard",
            "platform_user_count": get_user_model().objects.count(),
            "platform_property_count": Property.objects.count(),
            "platform_tenant_count": Tenant.objects.count(),
            "platform_active_lease_count": active_leases.count(),
            "platform_month_collected": month_collected,
            "platform_expected_rent": expected_rent,
            "platform_occupancy": round(occupied_count * 100 / unit_count) if unit_count else 0,
            "platform_open_maintenance_count": MaintenanceRequest.objects.exclude(
                status=MaintenanceRequest.Status.DONE
            ).count(),
            "recent_properties": Property.objects.select_related("owner").annotate(
                unit_count=Count("units")
            ).order_by("-created_at")[:6],
            "recent_activity": ActionLog.objects.select_related("user").all()[:8],
            "recent_maintenance": MaintenanceRequest.objects.select_related(
                "unit__property"
            ).exclude(status=MaintenanceRequest.Status.DONE)[:5],
        }
        return render(request, "admin_dashboard.html", context)

    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    landing_routes = {
        UserPreference.LandingPage.PORTFOLIO: "portfolio",
        UserPreference.LandingPage.CASH_FLOW: "cash_flow",
        UserPreference.LandingPage.MAINTENANCE: "maintenance",
    }
    if preferences.default_landing_page in landing_routes:
        return redirect(landing_routes[preferences.default_landing_page])
    today = timezone.localdate()
    active_leases = Lease.objects.filter(
        status__in=[Lease.Status.ACTIVE, Lease.Status.EXPIRING_SOON],
        end_date__gte=today,
        unit__property__in=accessible_properties(request.user),
        
    )
    expiry_tree = LeaseExpiryTree()
    for lease in active_leases.select_related("unit__property", "tenant"):
        expiry_tree.insert(lease.end_date, lease)
    expiring = []
    expiring_60_count = 0
    for lease in expiry_tree.in_order():
        days_until = (lease.end_date - today).days
        lease.days_until = days_until
        lease.urgency = "urgent" if days_until <= 30 else "soon" if days_until <= 60 else "ok"
        if days_until <= 60:
            expiring_60_count += 1
        expiring.append(lease)

    overdue_total = Payment.objects.filter(
        Q(status=Payment.Status.OVERDUE)
        | Q(status=Payment.Status.PENDING, payment_date__lt=today),
        lease__unit__property__in=accessible_properties(request.user),
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

    month_payments = Payment.objects.filter(
        payment_date__year=today.year,
        payment_date__month=today.month,
        status=Payment.Status.PAID,
        lease__unit__property__in=accessible_properties(request.user),
    )
    monthly_collected = month_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    monthly_expected = active_leases.aggregate(total=Sum("monthly_rent"))["total"] or Decimal("0.00")
    unit_count = Unit.objects.filter(property__in=accessible_properties(request.user)).count()
    occupied_count = active_leases.values("unit_id").distinct().count()
    recent_payments = list(
        Payment.objects.select_related("lease__tenant", "lease__unit__property")
        .filter(lease__unit__property__in=accessible_properties(request.user))
        .order_by("payment_date", "created_at")[:8]
    )
    payment_history = PaymentHistory()
    for payment in recent_payments:
        payment_history.append(payment)

    renewal_queue = RenewalQueue()
    for notice in RenewalNotice.objects.filter(
        sent_at__isnull=True,
        lease__unit__property__in=accessible_properties(request.user),
    ).select_related("lease__tenant"):
        renewal_queue.enqueue(notice)

    chart_labels = []
    chart_date_labels = []
    chart_values = []
    for month_offset in range(5, -1, -1):
        month_index = today.year * 12 + today.month - 1 - month_offset
        first_day = today.replace(year=month_index // 12, month=month_index % 12 + 1, day=1)
        next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
        total = Payment.objects.filter(
            payment_date__gte=first_day,
            payment_date__lt=next_month,
            status=Payment.Status.PAID,
            lease__unit__property__in=accessible_properties(request.user),
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        chart_labels.append(first_day.strftime("%b"))
        chart_date_labels.append(first_day.strftime("%B %Y"))
        from .currency import convert_amount
        chart_amount = convert_amount(total, preferences.currency)
        chart_values.append(float(chart_amount) if chart_amount is not None else None)

    context = {
        "active_page": "dashboard",
        "monthly_collected": monthly_collected,
        "monthly_expected": monthly_expected,
        "occupancy": round(occupied_count * 100 / unit_count) if unit_count else 0,
        "occupied_count": occupied_count,
        "unit_count": unit_count,
        "expiring_leases": expiring[:5],
        "expiring_60_count": expiring_60_count,
        "overdue_total": overdue_total,
        "recent_payments": list(payment_history.newest_first())[:5],
        "renewal_queue": list(renewal_queue),
        "chart_labels": chart_labels,
        "chart_date_labels": chart_date_labels,
        "chart_values": chart_values,
        "today": today,
        "show_onboarding_prompt": not preferences.onboarding_completed,
    }
    return render(request, "dashboard.html", context)



@login_required
@manager_account_required
def documents(request):
    form = DocumentForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        if not can_change_property(request.user, form.cleaned_data["property"], "create"):
            return HttpResponse("Your role does not permit uploads to this property.", status=403)
        document = form.save(commit=False)
        document.uploaded_by = request.user
        document.save()
        ActionLog.objects.create(
            user=request.user,
            action_type="document.uploaded",
            payload_snapshot={"id": document.pk, "title": document.title, "property": document.property.name},
        )
        messages.success(request, "Document uploaded.")
        return redirect("documents")

    items = Document.objects.filter(property__in=accessible_properties(request.user)).select_related("property", "uploaded_by")
    return render(request, "documents.html", {
        "active_page": "documents",
        "documents": items[:100],
        "form": form,
    })


@login_required
@manager_account_required
def download_document(request, document_id):
    document = get_object_or_404(
        Document.objects.filter(property__in=accessible_properties(request.user)),
        pk=document_id,
    )
    try:
        document.file.open("rb")
    except (OSError, ValueError):
        messages.error(request, "This document is currently unavailable.")
        return redirect("documents")
    filename = document.file.name.rsplit("/", 1)[-1]
    return FileResponse(document.file, as_attachment=True, filename=filename)


@login_required
@manager_account_required
def audit_log(request):
    logs = ActionLog.objects.all() if request.user.is_staff else ActionLog.objects.filter(user=request.user)
    selected_action = request.GET.get("action", "").strip()
    search_term = request.GET.get("q", "").strip()[:80]
    if selected_action:
        logs = logs.filter(action_type=selected_action)
    if search_term:
        logs = logs.filter(action_type__icontains=search_term)
    action_types = (ActionLog.objects.all() if request.user.is_staff else ActionLog.objects.filter(user=request.user)).values_list("action_type", flat=True).distinct().order_by("action_type")
    page_obj = Paginator(logs, 25).get_page(request.GET.get("page"))
    return render(request, "audit_log.html", {
        "active_page": "audit_log",
        "page_obj": page_obj,
        "action_types": action_types,
        "selected_action": selected_action,
        "search_term": search_term,
    })


@login_required
@manager_account_required
def onboarding(request):
    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    if request.method == "POST":
        preferences.onboarding_completed = True
        preferences.save(update_fields=["onboarding_completed", "updated_at"])
        messages.success(request, "Setup guide marked as complete. You can reopen it from Settings anytime.")
        return redirect("dashboard")

    steps = [
        {"title": "Add a property", "description": "Create the building or property you manage.", "url": reverse("records", args=["properties"]), "count": Property.objects.filter(owner=request.user).count(), "complete": Property.objects.filter(owner=request.user).exists(), "action": "Add property"},
        {"title": "Register rental units", "description": "Add units and set their rent and availability.", "url": reverse("portfolio"), "count": Unit.objects.filter(property__in=accessible_properties(request.user)).count(), "complete": Unit.objects.filter(property__in=accessible_properties(request.user)).exists(), "action": "Manage units"},
        {"title": "Add tenants", "description": "Keep tenant names and contact details in one place.", "url": reverse("records", args=["tenants"]), "count": Tenant.objects.filter(owner=request.user).count(), "complete": Tenant.objects.filter(owner=request.user).exists(), "action": "Add tenant"},
        {"title": "Create leases", "description": "Connect a tenant to a unit and record the lease dates and rent.", "url": reverse("records", args=["leases"]), "count": Lease.objects.filter(unit__property__in=accessible_properties(request.user)).count(), "complete": Lease.objects.filter(unit__property__in=accessible_properties(request.user)).exists(), "action": "Add lease"},
        {"title": "Record payments", "description": "Track rent payments and review your cash flow.", "url": reverse("cash_flow"), "count": Payment.objects.filter(lease__unit__property__in=accessible_properties(request.user)).count(), "complete": Payment.objects.filter(lease__unit__property__in=accessible_properties(request.user)).exists(), "action": "Open cash flow"},
        {"title": "Manage maintenance", "description": "Log repair requests and update their status as work progresses.", "url": reverse("maintenance"), "count": MaintenanceRequest.objects.filter(unit__property__in=accessible_properties(request.user)).count(), "complete": MaintenanceRequest.objects.filter(unit__property__in=accessible_properties(request.user)).exists(), "action": "Open maintenance"},
    ]
    completed_steps = sum(1 for step in steps if step["complete"])
    return render(request, "onboarding.html", {
        "active_page": "onboarding",
        "steps": steps,
        "completed_steps": completed_steps,
        "total_steps": len(steps),
        "progress_percent": round(completed_steps * 100 / len(steps)),
        "onboarding_completed": preferences.onboarding_completed,
    })


@login_required
@manager_account_required
def records(request, kind):
    if kind not in RECORD_CONFIG:
        return redirect("dashboard")
    title, model, form_class, singular = RECORD_CONFIG[kind]
    form = form_class(
        request.POST if request.method == "POST" else None,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        target = form.cleaned_data.get("property")
        if target is None and form.cleaned_data.get("unit"):
            target = form.cleaned_data["unit"].property
        if target is None and form.cleaned_data.get("lease"):
            target = form.cleaned_data["lease"].unit.property
        if target and not can_change_property(request.user, target, "create"):
            return HttpResponse("Your role does not permit creating records for this property.", status=403)
        if kind == "properties" and not request.user.is_staff:
            memberships_exist = PropertyMembership.objects.filter(user=request.user).exists()
            can_create_in_scope = any(
                can_change_property(request.user, prop, "create")
                for prop in accessible_properties(request.user)
            )
            if memberships_exist and not can_create_in_scope:
                return HttpResponse("Your role does not permit creating properties.", status=403)
        if kind == "tenants" and not request.user.is_staff and not any(can_change_property(request.user, prop, "create") for prop in accessible_properties(request.user)):
            return HttpResponse("Your role does not permit creating tenant records.", status=403)
        record = form.save(commit=False)
        if kind in ("properties", "tenants"):
            record.owner = request.user
        record.save()
        ActionLog.objects.create(
            user=request.user,
            action_type=f"{singular}.created",
            payload_snapshot={"id": record.pk, "label": str(record)},
        )
        messages.success(request, f"{singular.title()} saved.")
        return redirect("records", kind=kind)

    items = owned_records(kind, request.user)
    if kind == "units":
        items = items.select_related("property")
    elif kind == "leases":
        items = items.select_related("tenant", "unit__property")
    elif kind == "payments":
        items = items.select_related("lease__tenant", "lease__unit__property")
    return render(
        request,
        "records.html",
        {
            "active_page": kind,
            "title": title,
            "kind": kind,
            "items": items[:100],
            "form": form,
            "singular": singular,
        },
    )


@login_required
@manager_account_required
def edit_record(request, kind, record_id):
    if kind not in RECORD_CONFIG:
        return redirect("dashboard")
    title, model, form_class, singular = RECORD_CONFIG[kind]
    record = get_object_or_404(owned_records(kind, request.user), pk=record_id)
    target = (
        record if kind == "properties"
        else getattr(record, "property", None)
        or getattr(getattr(record, "unit", None), "property", None)
        or getattr(getattr(getattr(record, "lease", None), "unit", None), "property", None)
    )
    if target and not can_change_property(request.user, target, "edit"):
        return HttpResponse("Your role does not permit editing records for this property.", status=403)
    if kind == "tenants" and record.owner_id != request.user.pk and not request.user.is_staff:
        can_edit_linked_tenant = record.leases.filter(
            unit__property__in=accessible_properties(request.user)
        ).filter(
            Q(unit__property__owner=request.user)
            | Q(unit__property__memberships__user=request.user, unit__property__memberships__role__in=[
                PropertyMembership.Role.ADMIN, PropertyMembership.Role.MANAGER
            ])
        ).exists()
        if not can_edit_linked_tenant:
            return HttpResponse("Your role does not permit editing this tenant record.", status=403)
    form = form_class(
        request.POST if request.method == "POST" else None,
        instance=record,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        target = getattr(record, "property", None) or getattr(getattr(record, "unit", None), "property", None) or getattr(getattr(getattr(record, "lease", None), "unit", None), "property", None)
        if target and not can_change_property(request.user, target, "edit"):
            return HttpResponse("Your role does not permit editing records for this property.", status=403)
        record = form.save(commit=False)
        record.save()
        ActionLog.objects.create(
            user=request.user,
            action_type=f"{singular}.updated",
            payload_snapshot={"id": record.pk, "label": str(record)},
        )
        messages.success(request, f"{singular.title()} updated.")
        return redirect("records", kind=kind)
    return render(
        request,
        "record_edit.html",
        {"active_page": kind, "kind": kind, "title": title, "singular": singular, "form": form},
    )


@login_required
@manager_account_required
def delete_record(request, kind, record_id):
    if kind not in RECORD_CONFIG or kind == "payments":
        return redirect("dashboard")
    title, model, _, singular = RECORD_CONFIG[kind]
    record = get_object_or_404(owned_records(kind, request.user), pk=record_id)
    dependencies = {
        "properties": lambda: record.units.exists(),
        "units": lambda: record.leases.exists(),
        "tenants": lambda: record.leases.exists(),
        "leases": lambda: record.payments.exists(),
    }
    target = record if kind == "properties" else (
        getattr(record, "property", None) or getattr(getattr(record, "unit", None), "property", None)
    )
    if kind == "tenants" and record.owner_id != request.user.pk and not request.user.is_staff:
        can_delete_linked_tenant = record.leases.filter(
            unit__property__owner=request.user
        ).exists()
        if not can_delete_linked_tenant:
            return HttpResponse("Your role does not permit deleting this tenant record.", status=403)
    if target and not can_change_property(request.user, target, "delete"):
        return HttpResponse("Your role does not permit deleting records.", status=403)
    if request.method == "POST":
        if dependencies[kind]():
            messages.error(request, f"This {singular} has linked records and can’t be deleted yet.")
            return redirect("records", kind=kind)
        label = str(record)
        record.delete()
        ActionLog.objects.create(
            user=request.user,
            action_type=f"{singular}.deleted",
            payload_snapshot={"label": label},
        )
        messages.success(request, f"{singular.title()} deleted.")
        return redirect("records", kind=kind)
    return render(
        request,
        "record_delete.html",
        {"active_page": kind, "kind": kind, "title": title, "singular": singular, "record": record},
    )


@login_required
@manager_account_required
def queue_renewal(request, lease_id):
    lease = get_object_or_404(
        owned_records("leases", request.user).select_related("tenant", "unit"),
        pk=lease_id,
    )
    if request.method == "POST":
        if not can_change_property(request.user, lease.unit.property, "edit"):
            return HttpResponse("Your role does not permit renewal actions.", status=403)
        RenewalNotice.objects.get_or_create(
            lease=lease,
            sent_at__isnull=True,
            defaults={
                "payload_snapshot": {
                    "tenant": lease.tenant.company_name,
                    "unit": lease.unit.unit_number,
                    "end_date": lease.end_date.isoformat(),
                }
            },
        )
        messages.success(request, "Renewal reminder added to the action queue.")
    return redirect(reverse("records", kwargs={"kind": "leases"}))


def _build_notifications(user):
    # Platform administrators use the Admin Console audit feed, not portfolio alerts.
    if user.is_staff and not hasattr(user, "tenant_account"):
        return []
    preferences, _created = UserPreference.objects.get_or_create(user=user)
    today = timezone.localdate()
    lease_cutoff = today + timedelta(days=preferences.reminder_lease_days)
    rent_cutoff = today + timedelta(days=preferences.reminder_rent_days)
    alerts = []

    expiring_leases = Lease.objects.filter(
        unit__property__in=accessible_properties(user), 
        status__in=[Lease.Status.ACTIVE, Lease.Status.EXPIRING_SOON],
        end_date__gte=today, end_date__lte=lease_cutoff,
    ).select_related("tenant", "unit__property")
    for lease in expiring_leases:
        days_left = (lease.end_date - today).days
        alerts.append({
            "id": f"lease:{lease.pk}", "type": "lease",
            "title": f"Lease expiring: {lease.tenant.company_name}",
            "message": f"{lease.unit.property.name}, unit {lease.unit.unit_number} · {days_left} day(s) left",
            "url": reverse("records", kwargs={"kind": "leases"}),
            "date": lease.end_date.isoformat(),
        })

    payment_base = Payment.objects.filter(
        lease__unit__property__in=accessible_properties(user)
    ).select_related("lease__tenant", "lease__unit__property")
    overdue_payments = payment_base.filter(
        Q(status=Payment.Status.OVERDUE)
        | Q(status=Payment.Status.PENDING, payment_date__lt=today)
    )
    for payment in overdue_payments[:10]:
        alerts.append({
            "id": f"payment:{payment.pk}", "type": "payment",
            "title": f"Overdue payment: {payment.lease.tenant.company_name}",
            "message": f"{payment.lease.unit.property.name}, unit {payment.lease.unit.unit_number} · {format_money(payment.amount, preferences.currency)}",
            "url": reverse("records", kwargs={"kind": "payments"}),
            "date": payment.payment_date.isoformat(),
        })

    upcoming_payments = payment_base.filter(
        status=Payment.Status.PENDING, payment_date__gte=today, payment_date__lte=rent_cutoff,
    )
    for payment in upcoming_payments[:10]:
        alerts.append({
            "id": f"rent-due:{payment.pk}", "type": "payment",
            "title": f"Rent due soon: {payment.lease.tenant.company_name}",
            "message": f"{payment.lease.unit.property.name}, unit {payment.lease.unit.unit_number} · ₱{payment.amount:.2f}",
            "url": reverse("records", kwargs={"kind": "payments"}),
            "date": payment.payment_date.isoformat(),
        })

    if preferences.payment_received_alerts:
        received_payments = payment_base.filter(
            status=Payment.Status.PAID, payment_date__gte=today - timedelta(days=7), payment_date__lte=today,
        )
        for payment in received_payments[:10]:
            alerts.append({
                "id": f"payment-received:{payment.pk}", "type": "payment_received",
                "title": f"Payment received: {payment.lease.tenant.company_name}",
                "message": f"{payment.lease.unit.property.name}, unit {payment.lease.unit.unit_number} · ₱{payment.amount:.2f}",
                "url": reverse("records", kwargs={"kind": "payments"}),
                "date": payment.payment_date.isoformat(),
            })

    if preferences.vacancy_alerts:
        vacant_units = Unit.objects.filter(
            property__in=accessible_properties(user), status=Unit.Status.VACANT,
        ).select_related("property")
        for unit in vacant_units[:10]:
            alerts.append({
                "id": f"vacancy:{unit.pk}", "type": "vacancy",
                "title": f"Vacant unit: {unit.unit_number}",
                "message": f"{unit.property.name} · Unit is available for occupancy",
                "url": reverse("portfolio") + "?status=vacant",
                "date": today.isoformat(),
            })

    renewal_notices = RenewalNotice.objects.filter(sent_at__isnull=True, lease__unit__property__in=accessible_properties(user)).select_related("lease__tenant", "lease__unit__property")
    for notice in renewal_notices[:10]:
        alerts.append({
            "id": f"renewal:{notice.pk}", "type": "renewal",
            "title": f"Renewal reminder queued: {notice.lease.tenant.company_name}",
            "message": f"{notice.lease.unit.property.name}, unit {notice.lease.unit.unit_number}",
            "url": reverse("records", kwargs={"kind": "leases"}),
            "date": notice.queued_at.date().isoformat(),
        })

    maintenance_items = MaintenanceRequest.objects.filter(unit__property__in=accessible_properties(user), status__in=[MaintenanceRequest.Status.OPEN, MaintenanceRequest.Status.IN_PROGRESS]).select_related("unit__property")
    for item in maintenance_items[:10]:
        alerts.append({
            "id": f"maintenance:{item.pk}", "type": "maintenance",
            "title": f"New maintenance request: {item.issue}",
            "message": f"{item.unit.property.name}, unit {item.unit.unit_number} · {item.get_priority_display()} priority",
            "url": reverse("maintenance"),
            "date": item.created_at.date().isoformat(),
        })

    alerts.sort(key=lambda alert: alert["date"], reverse=True)
    return alerts[:20]


@login_required
def notifications(request):
    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    alerts = _build_notifications(request.user) if preferences.in_app_notifications else []
    if not preferences.lease_expiry_alerts:
        alerts = [item for item in alerts if item["type"] != "lease"]
    if not preferences.overdue_rent_alerts:
        alerts = [item for item in alerts if item["type"] != "payment"]
    if not preferences.maintenance_updates:
        alerts = [item for item in alerts if item["type"] != "maintenance"]
    if not preferences.payment_received_alerts:
        alerts = [item for item in alerts if item["type"] != "payment_received"]
    if not preferences.vacancy_alerts:
        alerts = [item for item in alerts if item["type"] != "vacancy"]
    read_keys = set(NotificationReadState.objects.filter(user=request.user, notification_key__in=[item["id"] for item in alerts]).values_list("notification_key", flat=True))
    for alert in alerts:
        alert["is_read"] = alert["id"] in read_keys
    unread_count = sum(not alert["is_read"] for alert in alerts)
    return JsonResponse({"notifications": alerts, "alert_count": unread_count, "unread_count": unread_count})


@login_required
def mark_notification_read(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required."}, status=405)
    key = request.POST.get("notification_id", "").strip()
    if not key or len(key) > 80:
        return JsonResponse({"error": "Invalid notification."}, status=400)
    if key not in {item["id"] for item in _build_notifications(request.user)}:
        return JsonResponse({"error": "Notification not found."}, status=404)
    NotificationReadState.objects.update_or_create(user=request.user, notification_key=key, defaults={"read_at": timezone.now()})
    return JsonResponse({"ok": True, "notification_id": key})


@login_required
def mark_all_notifications_read(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required."}, status=405)
    now = timezone.now()
    for item in _build_notifications(request.user):
        NotificationReadState.objects.update_or_create(user=request.user, notification_key=item["id"], defaults={"read_at": now})
    return JsonResponse({"ok": True})


@login_required
def notification_center(request):
    payload = json.loads(notifications(request).content.decode("utf-8"))
    return render(request, "notification_center.html", {"active_page": "notifications", "alerts": payload["notifications"], "alert_count": payload["alert_count"]})


def service_worker(request):
    worker_path = Path(django_settings.BASE_DIR) / "static" / "pwa" / "service-worker.js"
    response = HttpResponse(worker_path.read_text(encoding="utf-8"), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response



@login_required
@manager_account_required
def portfolio(request):
    form = UnitForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        if not can_change_property(request.user, form.cleaned_data["property"], "create"):
            return HttpResponse("Your role does not permit adding units.", status=403)
        unit = form.save()
        ActionLog.objects.create(
            user=request.user,
            action_type="unit.created",
            payload_snapshot={"id": unit.pk, "label": str(unit)},
        )
        messages.success(request, "Unit added to your portfolio.")
        return redirect("portfolio")

    all_units = Unit.objects.filter(property__in=accessible_properties(request.user)).select_related("property")
    selected_property_id = request.GET.get("property_id", "")
    if selected_property_id.isdigit():
        all_units = all_units.filter(property_id=int(selected_property_id))
    else:
        selected_property_id = ""
    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    status_filter = request.GET.get("status", preferences.default_portfolio_filter).lower()
    status_map = {
        "active": Unit.Status.OCCUPIED,
        "expiring": Unit.Status.EXPIRING,
        "overdue": Unit.Status.OVERDUE,
        "vacant": Unit.Status.VACANT,
    }
    units = all_units
    if status_filter in status_map:
        units = units.filter(status=status_map[status_filter])
    counts = {
        "all": all_units.count(),
        "active": all_units.filter(status=Unit.Status.OCCUPIED).count(),
        "expiring": all_units.filter(status=Unit.Status.EXPIRING).count(),
        "overdue": all_units.filter(status=Unit.Status.OVERDUE).count(),
        "vacant": all_units.filter(status=Unit.Status.VACANT).count(),
    }
    visible_properties = accessible_properties(request.user)
    if selected_property_id:
        selected_property_name = visible_properties.filter(pk=int(selected_property_id)).values_list("name", flat=True).first()
    elif visible_properties.count() == 1:
        selected_property_name = visible_properties.values_list("name", flat=True).first()
    else:
        selected_property_name = None
    return render(request, "portfolio.html", {
        "active_page": "portfolio",
        "selected_property_name": selected_property_name,
        "units": units,
        "counts": counts,
        "status_filter": status_filter,
        "properties_count": Property.objects.filter(owner=request.user).count(),
        "selected_property_id": selected_property_id,
        "form": form,
    })



@login_required
@manager_account_required
def update_maintenance_status(request, request_id):
    if request.method != "POST":
        return redirect("maintenance")
    item = get_object_or_404(
        MaintenanceRequest.objects.filter(unit__property__in=accessible_properties(request.user)),
        pk=request_id,
    )
    if not can_change_property(request.user, item.unit.property, "edit"):
        return HttpResponse("Your role does not permit changing maintenance status.", status=403)
    new_status = request.POST.get("status", "")
    valid_statuses = {value for value, _label in MaintenanceRequest.Status.choices}
    if new_status not in valid_statuses:
        messages.error(request, "Choose a valid maintenance status.")
        return redirect("maintenance")
    old_status = item.status
    if old_status == new_status:
        return redirect("maintenance")
    item.status = new_status
    item.save(update_fields=["status"])
    MaintenanceHistory.objects.create(
        request=item,
        changed_by=request.user,
        from_status=old_status,
        to_status=new_status,
        note=request.POST.get("history_note", "").strip()[:2000],
    )
    ActionLog.objects.create(
        user=request.user,
        action_type="maintenance.status_updated",
        payload_snapshot={
            "id": item.pk,
            "issue": item.issue,
            "from": old_status,
            "to": new_status,
        },
    )
    messages.success(request, f"Maintenance request marked {item.get_status_display().lower()}.")
    return redirect("maintenance")


@login_required
def settings(request):
    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    if request.method == "POST":
        is_tenant = hasattr(request.user, "tenant_account")
        choice_fields = {
            "theme": UserPreference.Theme,
            "currency": UserPreference.Currency,
            "date_format": UserPreference.DateFormat,
            "time_format": UserPreference.TimeFormat,
            "dashboard_density": UserPreference.Density,
        }
        if not is_tenant:
            choice_fields.update({
                "default_landing_page": UserPreference.LandingPage,
                "default_portfolio_filter": UserPreference.PortfolioFilter,
                "default_payment_view": UserPreference.PaymentView,
                "default_lease_duration": UserPreference.LeaseDuration,
                "default_maintenance_priority": UserPreference.MaintenancePriority,
            })
        boolean_fields = (
            ("maintenance_updates", "in_app_notifications")
            if is_tenant else (
                "lease_expiry_alerts", "overdue_rent_alerts", "payment_received_alerts",
                "maintenance_updates", "vacancy_alerts", "in_app_notifications",
            )
        )
        updates = {}
        errors = []
        for field, choices in choice_fields.items():
            value = request.POST.get(field, "")
            allowed = {choice for choice, _label in choices.choices}
            if value not in allowed:
                errors.append(f"Choose a valid option for {field.replace('_', ' ')}.")
            else:
                updates[field] = value
        language = request.POST.get("language", "")
        if language not in {"en", "fil"}:
            errors.append("Choose a valid language.")
        else:
            updates["language"] = language
        for field in boolean_fields:
            updates[field] = request.POST.get(field) == "on"
        reminder_fields = (("reminder_rent_days", 3, 30),) if is_tenant else (("reminder_lease_days", 30, 90), ("reminder_rent_days", 3, 30))
        for field, default, maximum in reminder_fields:
            raw_value = request.POST.get(field, str(default))
            try:
                value = int(raw_value)
                if not 0 <= value <= maximum:
                    raise ValueError
                updates[field] = value
            except (TypeError, ValueError):
                errors.append(f"{field.replace('_', ' ').capitalize()} must be between 0 and {maximum} days.")
        if errors:
            for error in errors:
                messages.error(request, error)
        else:
            for field, value in updates.items():
                setattr(preferences, field, value)
            preferences.save()
            messages.success(request, "Your preferences have been saved to your account.")
            return redirect("settings")
    return render(request, "settings.html", {
        "active_page": "settings",
        "preferences": preferences,
        "landing_page_choices": UserPreference.LandingPage.choices,
        "portfolio_filter_choices": UserPreference.PortfolioFilter.choices,
        "payment_view_choices": UserPreference.PaymentView.choices,
        "is_tenant": hasattr(request.user, "tenant_account"),
    })



@login_required
@manager_account_required
def cash_flow(request):
    today = timezone.localdate()
    payment_form = PaymentForm(user=request.user)
    expense_form = ExpenseForm(user=request.user)
    if request.method == "POST":
        entry_type = request.POST.get("entry_type", "payment")
        if entry_type == "expense":
            expense_form = ExpenseForm(request.POST, user=request.user)
            if expense_form.is_valid():
                if not can_change_property(request.user, expense_form.cleaned_data["property"], "create"):
                    return HttpResponse("Your role does not permit recording expenses.", status=403)
                expense = expense_form.save()
                ActionLog.objects.create(
                    user=request.user,
                    action_type="expense.created",
                    payload_snapshot={"id": expense.pk, "amount": str(expense.amount), "category": expense.category},
                )
                messages.success(request, "Expense recorded.")
                return redirect("cash_flow")
        else:
            payment_form = PaymentForm(request.POST, user=request.user)
            if payment_form.is_valid():
                if not can_change_property(request.user, payment_form.cleaned_data["lease"].unit.property, "create"):
                    return HttpResponse("Your role does not permit recording payments.", status=403)
                payment = payment_form.save()
                ActionLog.objects.create(
                    user=request.user,
                    action_type="payment.created",
                    payload_snapshot={"id": payment.pk, "amount": str(payment.amount)},
                )
                messages.success(request, "Payment recorded.")
                return redirect("cash_flow")

    owned_payments = Payment.objects.filter(
        lease__unit__property__in=accessible_properties(request.user),
    ).select_related("lease__unit__property", "lease__tenant")
    owned_expenses = Expense.objects.filter(property__in=accessible_properties(request.user)).select_related("property", "unit")
    preferences, _created = UserPreference.objects.get_or_create(user=request.user)
    payment_view = request.GET.get("view", preferences.default_payment_view)
    if payment_view == UserPreference.PaymentView.PREVIOUS:
        previous_month = today.replace(day=1) - timedelta(days=1)
        view_start = previous_month.replace(day=1)
        view_end = today.replace(day=1)
        owned_payments = owned_payments.filter(payment_date__gte=view_start, payment_date__lt=view_end)
        owned_expenses = owned_expenses.filter(expense_date__gte=view_start, expense_date__lt=view_end)
    elif payment_view != UserPreference.PaymentView.ALL:
        payment_view = UserPreference.PaymentView.CURRENT
        owned_payments = owned_payments.filter(payment_date__year=today.year, payment_date__month=today.month)
        owned_expenses = owned_expenses.filter(expense_date__year=today.year, expense_date__month=today.month)
    month_payments = owned_payments.filter(
        payment_date__year=today.year,
        payment_date__month=today.month,
        status=Payment.Status.PAID,
    )
    month_expenses = owned_expenses.filter(
        expense_date__year=today.year,
        expense_date__month=today.month,
    )
    income = month_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    expenses = month_expenses.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    overdue = owned_payments.filter(status=Payment.Status.OVERDUE).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    recent_payments = owned_payments.order_by("-payment_date", "-created_at")[:8]
    recent_expenses = owned_expenses.order_by("-expense_date", "-created_at")[:8]
    return render(request, "cash_flow.html", {
        "active_page": "payments",
        "today": today,
        "income": income,
        "expenses": expenses,
        "net_cash_flow": income - expenses,
        "overdue": overdue,
        "recent_payments": recent_payments,
        "recent_expenses": recent_expenses,
        "payment_view": payment_view,
        "payment_form": payment_form,
        "expense_form": expense_form,
    })



@login_required
@manager_account_required
def maintenance(request):
    form = MaintenanceRequestForm(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        if not can_change_property(request.user, form.cleaned_data["unit"].property, "create"):
            return HttpResponse("Your role does not permit creating maintenance requests.", status=403)
        item = form.save()
        photo = form.cleaned_data.get("photo")
        if photo:
            MaintenanceAttachment.objects.create(
                request=item, uploaded_by=request.user, image=photo
            )
        MaintenanceHistory.objects.create(
            request=item,
            changed_by=request.user,
            from_status="",
            to_status=MaintenanceRequest.Status.OPEN,
            note="Request created",
        )
        ActionLog.objects.create(
            user=request.user,
            action_type="maintenance.created",
            payload_snapshot={"id": item.pk, "issue": item.issue},
        )
        messages.success(request, "Maintenance request submitted.")
        return redirect("maintenance")

    owned = MaintenanceRequest.objects.filter(
        unit__property__in=accessible_properties(request.user)
    ).select_related("unit__property")
    status_filter = request.GET.get("status", "all").upper()
    status_values = {
        "OPEN": MaintenanceRequest.Status.OPEN,
        "IN_PROGRESS": MaintenanceRequest.Status.IN_PROGRESS,
        "DONE": MaintenanceRequest.Status.DONE,
    }
    items = owned.filter(status=status_values[status_filter]) if status_filter in status_values else owned
    counts = {
        "all": owned.count(),
        "open": owned.filter(status=MaintenanceRequest.Status.OPEN).count(),
        "in_progress": owned.filter(status=MaintenanceRequest.Status.IN_PROGRESS).count(),
        "done": owned.filter(status=MaintenanceRequest.Status.DONE).count(),
    }
    return render(request, "maintenance.html", {
        "active_page": "maintenance",
        "items": items.prefetch_related("attachments", "history__changed_by")[:50],
        "counts": counts,
        "status_filter": status_filter.lower(),
        "form": form,
    })


class StrideLeaseLoginView(LoginView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        role = self.request.GET.get("role", "")
        context["remembered_account_role"] = role if role in {"admin", "manager", "tenant"} else ""
        context["remembered_account_email"] = self.request.GET.get("account_email", "")
        context["add_account_mode"] = self.request.GET.get("add_account") == "1"
        return context

    def get_success_url(self):
        if self.request.POST.get("role") == "tenant":
            return reverse("tenant_portal")
        return super().get_success_url()


@login_required
def link_tenant_account(request, tenant_id):
    if request.method != "POST":
        return redirect("records", kind="tenants")
    tenant = get_object_or_404(Tenant, pk=tenant_id, owner=request.user)
    email = request.POST.get("email", "").strip().lower()
    if not email or email != (tenant.email or "").strip().lower():
        messages.error(request, "The account email must exactly match the email saved on this tenant record.")
        return redirect("records", kind="tenants")
    from django.contrib.auth import get_user_model
    account_user = get_user_model().objects.filter(email__iexact=email).first()
    if not account_user:
        messages.error(request, "No StrideLease account uses that email yet. Ask the tenant to create a standard account first.")
        return redirect("records", kind="tenants")
    if account_user.is_staff or account_user.is_superuser or hasattr(account_user, "tenant_account"):
        messages.error(request, "That account cannot be linked as a tenant.")
        return redirect("records", kind="tenants")
    if TenantAccount.objects.filter(tenant=tenant).exclude(user=account_user).exists():
        messages.error(request, "This tenant is already linked to a different account.")
        return redirect("records", kind="tenants")
    if TenantAccount.objects.filter(user=account_user).exclude(tenant=tenant).exists():
        messages.error(request, "That account is already linked to another tenant.")
        return redirect("records", kind="tenants")
    TenantAccount.objects.update_or_create(tenant=tenant, defaults={"user": account_user})
    ActionLog.objects.create(user=request.user, action_type="tenant.portal_linked", payload_snapshot={"tenant_id": tenant.pk, "account_id": account_user.pk})
    messages.success(request, f"Tenant portal access linked for {tenant.company_name}.")
    return redirect("records", kind="tenants")


@login_required
def tenant_portal(request):
    account = getattr(request.user, "tenant_account", None)
    if account is None:
        return redirect("dashboard")
    tenant = account.tenant
    UserPreference.objects.get_or_create(user=request.user)
    active_properties = Property.objects.filter(is_suspended=False)
    leases = Lease.objects.filter(tenant=tenant, unit__property__in=active_properties).select_related("unit__property").order_by("-start_date")
    active_lease = leases.filter(status__in=[Lease.Status.ACTIVE, Lease.Status.EXPIRING_SOON]).order_by("-end_date").first()
    payments = Payment.objects.filter(lease__tenant=tenant, lease__unit__property__in=active_properties).select_related("lease__unit__property").order_by("-payment_date", "-created_at")[:50]
    maintenance_queryset = MaintenanceRequest.objects.filter(unit__leases__tenant=tenant, unit__property__in=active_properties).select_related("unit__property").distinct().order_by("-created_at")
    maintenance_requests = maintenance_queryset[:50]
    outstanding_total = Payment.objects.filter(lease__tenant=tenant, lease__unit__property__in=active_properties, status__in=[Payment.Status.PENDING, Payment.Status.OVERDUE]).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    paid_total = Payment.objects.filter(lease__tenant=tenant, lease__unit__property__in=active_properties, status=Payment.Status.PAID).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    open_maintenance_count = maintenance_queryset.exclude(status=MaintenanceRequest.Status.DONE).count()
    section = request.GET.get("section", "dashboard")
    if section not in {"dashboard", "lease", "payments", "maintenance"}:
        section = "dashboard"
    if request.method == "POST":
        issue = request.POST.get("issue", "").strip()
        details = request.POST.get("details", "").strip()
        if not active_lease:
            messages.error(request, "You need an active lease to submit a maintenance request.")
        elif not issue or len(issue) > 160:
            messages.error(request, "Enter an issue (up to 160 characters).")
        elif len(details) > 2000:
            messages.error(request, "Please keep the additional details under 2,000 characters.")
        else:
            item = MaintenanceRequest.objects.create(unit=active_lease.unit, issue=issue, details=details, priority=MaintenanceRequest.Priority.NORMAL)
            MaintenanceHistory.objects.create(request=item, changed_by=request.user, from_status="", to_status=MaintenanceRequest.Status.OPEN, note="Submitted by tenant")
            ActionLog.objects.create(user=request.user, action_type="tenant.maintenance_submitted", payload_snapshot={"request_id": item.pk, "tenant_id": tenant.pk})
            messages.success(request, "Your maintenance request has been submitted.")
            return redirect(f"{reverse('tenant_portal')}?section=maintenance")
        section = "maintenance"
    page_titles = {"dashboard": "Dashboard", "lease": "My Lease", "payments": "Rent & Payments", "maintenance": "Maintenance"}
    return render(request, "tenant_portal.html", {
        "active_page": f"tenant_{section}", "tenant_section": section,
        "tenant_page_title": page_titles[section], "tenant": tenant,
        "leases": leases, "active_lease": active_lease, "payments": payments,
        "maintenance_requests": maintenance_requests,
        "outstanding_total": outstanding_total, "paid_total": paid_total,
        "open_maintenance_count": open_maintenance_count,
    })
