def workspace(request):
    if not request.user.is_authenticated:
        return {}
    from django.db.models import Q
    from .models import MaintenanceRequest, PlatformConfiguration, Property
    from .permissions import accessible_properties

    platform_config = PlatformConfiguration.objects.first()
    announcement = (
        platform_config.announcement_message
        if platform_config and platform_config.announcement_enabled
        else ""
    )
    return {
        "workspace_properties": Property.objects.filter(
            Q(owner=request.user) | Q(memberships__user=request.user)
        ).distinct().order_by("name"),
        "open_maintenance_count": (
            MaintenanceRequest.objects.exclude(status=MaintenanceRequest.Status.DONE).count()
            if request.user.is_staff and not hasattr(request.user, "tenant_account")
            else MaintenanceRequest.objects.filter(
                unit__property__in=accessible_properties(request.user),
                status=MaintenanceRequest.Status.OPEN,
            ).count()
        ),
        "platform_announcement": announcement,
        "platform_support_email": platform_config.support_email if platform_config else "",
    }
