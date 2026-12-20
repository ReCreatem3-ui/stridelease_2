from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .models import ActionLog, Property, PropertyMembership, TenantAccount
from .permissions import is_tenant_account


def _team_properties(user):
    """Properties whose team the user is allowed to access."""
    if user.is_staff:
        return Property.objects.all()
    if is_tenant_account(user):
        return Property.objects.none()
    return Property.objects.filter(is_suspended=False).filter(
        Q(owner=user)
        | Q(
            memberships__user=user,
            memberships__role__in=[
                PropertyMembership.Role.ADMIN,
                PropertyMembership.Role.MANAGER,
                PropertyMembership.Role.VIEWER,
            ],
        )
    ).distinct()


def _team_access_level(user, property_obj):
    """Return the user's team-management level for one property."""
    if user.is_staff:
        return "platform_admin"
    if is_tenant_account(user):
        return None
    if property_obj.is_suspended:
        return None
    if property_obj.owner_id == user.pk:
        return "owner"
    role = PropertyMembership.objects.filter(
        property=property_obj, user=user
    ).values_list("role", flat=True).first()
    if role == PropertyMembership.Role.ADMIN:
        return "property_admin"
    if role == PropertyMembership.Role.MANAGER:
        return "manager"
    if role == PropertyMembership.Role.VIEWER:
        return "viewer"
    return None


def _can_manage_member(access_level, membership=None, new_role=None):
    if access_level in {"platform_admin", "owner", "property_admin"}:
        return True
    if access_level != "manager":
        return False
    # Managers can manage Manager/Viewer access, but cannot grant, edit,
    # or revoke a Property Admin membership.
    if new_role == PropertyMembership.Role.ADMIN:
        return False
    if membership and membership.role == PropertyMembership.Role.ADMIN:
        return False
    return True


@login_required
def teams(request):
    if is_tenant_account(request.user):
        return redirect("tenant_portal")

    properties = _team_properties(request.user)
    selected_id = request.GET.get("property_id", "")
    selected = properties.filter(pk=selected_id).first() if selected_id.isdigit() else properties.first()
    if not selected:
        return render(request, "teams.html", {
            "active_page": "teams",
            "properties": properties,
            "selected_property": None,
            "members": [],
        })

    access_level = _team_access_level(request.user, selected)
    if not access_level:
        return HttpResponseForbidden("You do not have access to manage this property's team.")

    if request.method == "POST":
        if not _can_manage_member(access_level):
            return HttpResponseForbidden("Your role does not permit team changes.")

        email = request.POST.get("email", "").strip()
        role = request.POST.get("role", PropertyMembership.Role.VIEWER)
        member = get_user_model().objects.filter(email__iexact=email).exclude(pk=request.user.pk).first()

        if role not in PropertyMembership.Role.values:
            messages.error(request, "Select a valid role.")
        elif not _can_manage_member(access_level, new_role=role):
            messages.error(request, "Managers can only assign Manager or Viewer access.")
        elif not member:
            messages.error(request, "That email must belong to an existing StrideLease account.")
        elif hasattr(member, "tenant_account"):
            messages.error(request, "Tenant portal accounts cannot be added to a property team.")
        elif member.is_staff:
            messages.error(request, "Administrator accounts already have platform-wide access.")
        else:
            existing = PropertyMembership.objects.filter(property=selected, user=member).first()
            if existing and not _can_manage_member(access_level, membership=existing, new_role=role):
                messages.error(request, "Your role does not permit changing this member's access.")
            else:
                membership, created = PropertyMembership.objects.update_or_create(
                    property=selected,
                    user=member,
                    defaults={"role": role, "invited_by": request.user},
                )
                ActionLog.objects.create(
                    user=request.user,
                    action_type="team.member_added" if created else "team.role_updated",
                    payload_snapshot={
                        "property_id": selected.pk,
                        "member_id": member.pk,
                        "role": role,
                    },
                )
                messages.success(request, "Team member added." if created else "Member role updated.")
                return redirect(reverse("teams") + "?property_id=" + str(selected.pk))

    members = PropertyMembership.objects.filter(property=selected).select_related("user", "invited_by")
    return render(request, "teams.html", {
        "active_page": "teams",
        "properties": properties,
        "selected_property": selected,
        "members": members,
        "team_access_level": access_level,
        "can_manage_team": _can_manage_member(access_level),
        "can_assign_property_admin": access_level in {"platform_admin", "owner", "property_admin"},
    })


@login_required
def remove_team_member(request, property_id, membership_id):
    if hasattr(request.user, "tenant_account"):
        return redirect("tenant_portal")
    prop = get_object_or_404(_team_properties(request.user), pk=property_id)
    access_level = _team_access_level(request.user, prop)
    membership = get_object_or_404(PropertyMembership, pk=membership_id, property=prop)

    if request.method != "POST":
        return redirect(reverse("teams") + "?property_id=" + str(prop.pk))
    if not _can_manage_member(access_level, membership=membership):
        return HttpResponseForbidden("Your role does not permit revoking this member's access.")

    member_id = membership.user_id
    membership.delete()
    ActionLog.objects.create(
        user=request.user,
        action_type="team.member_removed",
        payload_snapshot={"property_id": prop.pk, "member_id": member_id},
    )
    messages.success(request, "Team access revoked.")
    return redirect(reverse("teams") + "?property_id=" + str(prop.pk))
