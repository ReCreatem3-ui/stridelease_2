from pathlib import Path

from django import forms
from django.db.models import Q

from .models import Document, Expense, Lease, MaintenanceRequest, Payment, Property, Tenant, Unit
from .permissions import accessible_properties


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-input"
        if user is not None:
            if "property" in self.fields:
                self.fields["property"].queryset = accessible_properties(user)
            if "unit" in self.fields:
                self.fields["unit"].queryset = Unit.objects.filter(property__in=accessible_properties(user))
            if "tenant" in self.fields:
                self.fields["tenant"].queryset = Tenant.objects.filter(Q(owner=user) | Q(leases__unit__property__in=accessible_properties(user))).distinct()
            if "lease" in self.fields:
                self.fields["lease"].queryset = Lease.objects.filter(unit__property__in=accessible_properties(user))


class PropertyForm(StyledModelForm):
    class Meta:
        model = Property
        fields = ["name", "address"]


class UnitForm(StyledModelForm):
    class Meta:
        model = Unit
        fields = ["property", "unit_number", "monthly_rent", "status", "floor", "sq_ft", "base_tax_rate"]
        widgets = {
            "floor": forms.HiddenInput(),
            "sq_ft": forms.HiddenInput(),
            "base_tax_rate": forms.HiddenInput(),
            "status": forms.HiddenInput(),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields["floor"].required = False
        self.fields["sq_ft"].initial = 1
        self.fields["sq_ft"].required = False
        self.fields["base_tax_rate"].initial = 0
        self.fields["base_tax_rate"].required = False


class TenantForm(StyledModelForm):
    class Meta:
        model = Tenant
        fields = ["company_name", "contact_name", "email", "phone"]


class LeaseForm(StyledModelForm):
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        if user is not None and not kwargs.get("instance"):
            from datetime import date
            from calendar import monthrange
            from .models import UserPreference

            preferences, _created = UserPreference.objects.get_or_create(user=user)
            start = date.today()
            months = int(preferences.default_lease_duration)
            month_index = start.year * 12 + start.month - 1 + months
            target_year, target_month = divmod(month_index, 12)
            target_month += 1
            end_day = min(start.day, monthrange(target_year, target_month)[1])
            self.fields["start_date"].initial = start
            self.fields["end_date"].initial = date(target_year, target_month, end_day)

    class Meta:
        model = Lease
        fields = ["unit", "tenant", "start_date", "end_date", "monthly_rent", "cam_share_pct", "status"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }


class PaymentForm(StyledModelForm):
    class Meta:
        model = Payment
        fields = ["lease", "payment_date", "amount", "status", "notes"]
        widgets = {"payment_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields["lease"].queryset = self.fields["lease"].queryset.select_related("unit__property", "tenant")
        self.fields["lease"].label_from_instance = lambda lease: f"Unit {lease.unit.unit_number} · {lease.unit.property.name} · {lease.tenant.company_name}"



class MaintenanceRequestForm(StyledModelForm):
    photo = forms.ImageField(required=False, help_text="Optional. JPG or PNG, up to 5 MB.")

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and photo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("The photo must be 5 MB or smaller.")
        return photo

    class Meta:
        model = MaintenanceRequest
        fields = ["issue", "unit", "priority", "details"]
        widgets = {"details": forms.Textarea(attrs={"rows": 3}), "priority": forms.RadioSelect()}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        if user is not None:
            self.fields["unit"].queryset = Unit.objects.filter(property__in=accessible_properties(user)).select_related("property")
            self.fields["unit"].label_from_instance = lambda unit: f"Unit {unit.unit_number} · {unit.property.name}"
            from .models import UserPreference
            preferences, _created = UserPreference.objects.get_or_create(user=user)
            self.fields["priority"].initial = preferences.default_maintenance_priority


class ExpenseForm(StyledModelForm):
    class Meta:
        model = Expense
        fields = ["property", "unit", "category", "expense_date", "amount", "notes"]
        widgets = {"expense_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        if user is not None:
            self.fields["property"].queryset = accessible_properties(user)
            self.fields["unit"].queryset = Unit.objects.filter(property__in=accessible_properties(user))
        self.fields["unit"].required = False



class DocumentForm(StyledModelForm):
    class Meta:
        model = Document
        fields = ["property", "title", "description", "file"]

    def clean_file(self):
        uploaded = self.cleaned_data.get("file")
        if not uploaded:
            return uploaded
        allowed_extensions = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".png", ".jpg", ".jpeg"}
        extension = Path(uploaded.name).suffix.lower()
        if extension not in allowed_extensions:
            raise forms.ValidationError("Upload a PDF, Office document, or JPG/PNG image.")
        if uploaded.size > 10 * 1024 * 1024:
            raise forms.ValidationError("The maximum document size is 10 MB.")
        return uploaded
