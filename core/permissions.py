from django.db.models import Q

from .models import Property, PropertyMembership


def accessible_properties(user):
    return Property.objects.filter(Q(owner=user) | Q(memberships__user=user)).distinct()


def role_for_property(user, property_obj):
    if property_obj.owner_id == user.pk:
        return "OWNER"
    membership = PropertyMembership.objects.filter(property=property_obj, user=user).only("role").first()
    return membership.role if membership else None


def can_view_property(user, property_obj):
    return role_for_property(user, property_obj) is not None


def can_change_property(user, property_obj, action="edit"):
    role = role_for_property(user, property_obj)
    if role in {"OWNER", "ADMIN"}:
        return True
    if role == "MANAGER":
        return action in {"create", "edit"}
    return False
