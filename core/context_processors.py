def workspace(request):
    if not request.user.is_authenticated:
        return {}
    from django.db.models import Q
    from .models import Property
    return {
        "workspace_properties": Property.objects.filter(Q(owner=request.user) | Q(memberships__user=request.user)).distinct().order_by("name"),
    }
