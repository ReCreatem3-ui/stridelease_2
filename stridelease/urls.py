from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

from core import views as core_views
from core.auth_forms import StrideLeaseAuthenticationForm


urlpatterns = [
    path("admin/", admin.site.urls),
    path("service-worker.js", core_views.service_worker, name="service_worker"),
    path("accounts/login/", core_views.StrideLeaseLoginView.as_view(template_name="login.html", authentication_form=StrideLeaseAuthenticationForm), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/password-reset/", auth_views.PasswordResetView.as_view(template_name="password_reset_form.html", email_template_name="password_reset_email.txt", subject_template_name="password_reset_subject.txt"), name="password_reset"),
    path("accounts/password-reset/done/", auth_views.PasswordResetDoneView.as_view(template_name="password_reset_done.html"), name="password_reset_done"),
    path("accounts/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(template_name="password_reset_confirm.html"), name="password_reset_confirm"),
    path("accounts/reset/done/", auth_views.PasswordResetCompleteView.as_view(template_name="password_reset_complete.html"), name="password_reset_complete"),
    path("accounts/signup/", core_views.sign_up, name="signup"),
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
