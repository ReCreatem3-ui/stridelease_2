from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from .models import ActionLog, Property, PropertyMembership

@login_required
def teams(request):
    properties = Property.objects.filter(owner=request.user)
    selected_id = request.GET.get('property_id', '')
    selected = properties.filter(pk=selected_id).first() if selected_id.isdigit() else properties.first()
    if not selected:
        return render(request, 'teams.html', {'active_page': 'teams', 'properties': properties, 'selected_property': None, 'members': []})
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        role = request.POST.get('role', PropertyMembership.Role.VIEWER)
        member = get_user_model().objects.filter(email__iexact=email).exclude(pk=request.user.pk).first()
        if role not in PropertyMembership.Role.values:
            messages.error(request, 'Select a valid role.')
        elif not member:
            messages.error(request, 'That email must belong to an existing StrideLease account.')
        else:
            membership, created = PropertyMembership.objects.update_or_create(property=selected, user=member, defaults={'role': role, 'invited_by': request.user})
            ActionLog.objects.create(user=request.user, action_type='team.member_added' if created else 'team.role_updated', payload_snapshot={'property_id': selected.pk, 'member_id': member.pk, 'role': role})
            messages.success(request, 'Team member added.' if created else 'Member role updated.')
            return redirect(reverse('teams') + '?property_id=' + str(selected.pk))
    members = PropertyMembership.objects.filter(property=selected).select_related('user', 'invited_by')
    return render(request, 'teams.html', {'active_page': 'teams', 'properties': properties, 'selected_property': selected, 'members': members})

@login_required
def remove_team_member(request, property_id, membership_id):
    prop = get_object_or_404(Property, pk=property_id, owner=request.user)
    membership = get_object_or_404(PropertyMembership, pk=membership_id, property=prop)
    if request.method == 'POST':
        member_id = membership.user_id
        membership.delete()
        ActionLog.objects.create(user=request.user, action_type='team.member_removed', payload_snapshot={'property_id': prop.pk, 'member_id': member_id})
        messages.success(request, 'Team access revoked.')
    return redirect(reverse('teams') + '?property_id=' + str(prop.pk))