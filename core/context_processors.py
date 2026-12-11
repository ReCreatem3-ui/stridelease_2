def workspace(request):
    if not request.user.is_authenticated:
        return {}
    from .models import Property
    return {
        "workspace_properties": Property.objects.filter(owner=request.user).order_by("name"),
    }
