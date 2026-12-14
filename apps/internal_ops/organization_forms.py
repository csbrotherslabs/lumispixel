from django import forms
from django.db.models import Q

from .models import Department, EmployeeProfile
from .record_permissions import directory_eligibility


class OrganizationForm(forms.Form):
    name = forms.CharField(max_length=120)
    description = forms.CharField(max_length=4000, required=False, widget=forms.Textarea(attrs={"rows": 4}))
    is_active = forms.BooleanField(required=False, initial=True, label="Active")
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 2}))
    version = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, obj=None, **kwargs):
        super().__init__(*args, **kwargs)
        if obj is None:
            self.fields["code"] = forms.SlugField(max_length=self.code_length, help_text="Permanent identifier; cannot be changed after creation.")
            self.fields["version"].required = False
        else:
            self.fields["version"].required = True
            self.initial.update(name=obj.name, description=obj.description, is_active=obj.is_active,
                                version=obj.updated_at.isoformat())
        for field in self.fields.values():
            if not isinstance(field.widget, (forms.CheckboxInput, forms.HiddenInput)):
                field.widget.attrs["class"] = "emp-field"


class DepartmentForm(OrganizationForm):
    code_length = 60

    def __init__(self, *args, obj=None, **kwargs):
        super().__init__(*args, obj=obj, **kwargs)
        if obj is not None:
            self.fields["leader"] = forms.ModelChoiceField(
                queryset=EmployeeProfile.objects.filter(
                    (Q(department=obj) & directory_eligibility()) | Q(pk=obj.leader_id)
                ).select_related("user"),
                required=False, initial=obj.leader_id,
                help_text="Leadership does not grant additional permissions.",
                widget=forms.Select(attrs={"class": "emp-field"}),
            )


class RoleForm(OrganizationForm):
    code_length = 80

    def __init__(self, *args, obj=None, **kwargs):
        super().__init__(*args, obj=obj, **kwargs)
        if obj is None:
            self.fields["department"] = forms.ModelChoiceField(
                queryset=Department.objects.filter(is_active=True), required=False,
                help_text="Blank means company-wide. Department binding cannot be changed later.",
                widget=forms.Select(attrs={"class": "emp-field"}),
            )


class ReportingForm(forms.Form):
    manager = forms.ModelChoiceField(queryset=EmployeeProfile.objects.none(), required=False,
                                     widget=forms.Select(attrs={"class": "emp-field"}))
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3, "class": "emp-field"}))
    version = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["manager"].queryset = EmployeeProfile.objects.filter(directory_eligibility()).exclude(
            pk=employee.pk).select_related("user")
        self.initial.update(manager=employee.manager_id, version=employee.updated_at.isoformat())
