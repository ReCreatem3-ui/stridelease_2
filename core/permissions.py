from functools import wraps

from django.db.models import Q
from django.shortcuts import redirect

from .models import Property, PropertyMembership


def is_tenant_account(user):
    return bool(user.is_authenticated and hasattr(user, "tenant_account"))


def manager_account_required(view_func):
    """Keep tenant portal accounts out of property-manager workflows."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if is_tenant_account(request.user):
            return redirect("tenant_portal")
        return view_func(request, *args, **kwargs)
    return _wrapped


def accessible_properties(user):
    """Return only properties the account may access; staff are platform-wide."""
    if not user.is_authenticated or is_tenant_account(user):
        return Property.objects.none()
    if user.is_staff:
        return Property.objects.all()
    return Property.objects.filter(is_suspended=False).filter(
        Q(owner=user) | Q(memberships__user=user)
    ).distinct()


def role_for_property(user, property_obj):
    if not user.is_authenticated or is_tenant_account(user):
        return None
    if user.is_staff:
        return "PLATFORM_ADMIN"
    if property_obj.is_suspended:
        return None
    if property_obj.owner_id == user.pk:
        return "OWNER"
    membership = PropertyMembership.objects.filter(
        property=property_obj, user=user
    ).only("role").first()
    return membership.role if membership else None


def can_view_property(user, property_obj):
    return role_for_property(user, property_obj) is not None


def can_change_property(user, property_obj, action="edit"):
    role = role_for_property(user, property_obj)
    if role in {"PLATFORM_ADMIN", "OWNER", "ADMIN"}:
        return True
    if role == "MANAGER":
        return action in {"create", "edit"}
    return False
