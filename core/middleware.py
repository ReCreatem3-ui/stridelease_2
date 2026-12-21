class TenantPortalIsolationMiddleware:
    """Keep tenant-linked accounts out of every property-management route."""
    ALLOWED_PREFIXES = (
        "/tenant-portal/",
        "/settings/",
        "/accounts/login/",
        "/accounts/password-change/",
        "/accounts/logout/",
        "/static/",
        "/media/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and hasattr(user, "tenant_account"):
            if request.path == "/accounts/login/" and request.GET.get("add_account") != "1":
                from django.shortcuts import redirect
                return redirect("tenant_portal")
            if not request.path.startswith(self.ALLOWED_PREFIXES):
                from django.shortcuts import redirect
                return redirect("tenant_portal")
        return self.get_response(request)
