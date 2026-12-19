from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm


class StrideLeaseAuthenticationForm(AuthenticationForm):
    ROLE_CHOICES = (
        ("manager", "Property Manager"),
        ("admin", "Admin"),
        ("tenant", "Tenant"),
    )
    role = forms.ChoiceField(
        choices=ROLE_CHOICES,
        initial="manager",
        widget=forms.RadioSelect,
        label="Account type",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget = forms.EmailInput(attrs={
            "class": "form-input",
            "placeholder": "Juan@stridelease.example",
            "autocomplete": "username",
            "inputmode": "email",
        })
        self.fields["password"].label = "Password"
        self.fields["password"].widget.attrs.update({
            "class": "form-input",
            "placeholder": "Enter your password",
            "autocomplete": "current-password",
        })
        self.fields["role"].widget.attrs["class"] = "login-role-option"

    def clean(self):
        identifier = self.cleaned_data.get("username", "").strip()
        if identifier and "@" in identifier:
            user = get_user_model().objects.filter(email__iexact=identifier).only("username").first()
            if user:
                self.cleaned_data["username"] = user.username
        return super().clean()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        selected_role = self.cleaned_data.get("role", "manager")
        if selected_role == "admin" and not (user.is_staff or user.is_superuser):
            raise forms.ValidationError(
                "This account does not have administrator access.",
                code="invalid_login",
            )
        if selected_role == "manager" and (user.is_staff or user.is_superuser):
            raise forms.ValidationError(
                "Choose Admin for this administrator account.",
                code="invalid_login",
            )
        if selected_role == "tenant" and not hasattr(user, "tenant_account"):
            raise forms.ValidationError(
                "This account has not been linked to a tenant record. Ask your property manager for access.",
                code="invalid_login",
            )
        if selected_role != "tenant" and hasattr(user, "tenant_account"):
            raise forms.ValidationError(
                "This is a tenant account. Choose Tenant to sign in.",
                code="invalid_login",
            )


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(max_length=150, label="First name")
    last_name = forms.CharField(max_length=150, label="Last name")
    email = forms.EmailField()

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-input"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email
