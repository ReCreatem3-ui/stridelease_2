from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views


urlpatterns = [
    path("admin/", admin.site.urls),
    path("service-worker.js", core_views.service_worker, name="service_worker"),
    path("accounts/login/", auth_views.LoginView.as_view(template_name="login.html"), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/signup/", core_views.sign_up, name="signup"),
    path("", include("core.urls")),
]
