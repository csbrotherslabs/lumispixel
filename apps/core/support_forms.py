from django import forms

from apps.internal_ops.models import SupportTicket


class SupportTicketIntakeForm(forms.ModelForm):
    category = forms.ChoiceField(
        choices=SupportTicket.Category.choices,
        widget=forms.RadioSelect(),
        error_messages={"required": "Choose the category that best matches your issue."},
    )

    # Keep compatibility with existing integrations that submit a subject.
    subject = forms.CharField(max_length=180, required=False)

    class Meta:
        model = SupportTicket
        fields = ("category", "subject", "description", "related_url")
        widgets = {
            "subject": forms.TextInput(
                attrs={
                    "class": "hc-field",
                    "placeholder": "Example: Client cannot open wedding gallery",
                    "autocomplete": "off",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "hc-field",
                    "rows": 5,
                    "maxlength": 12000,
                    "placeholder": "Describe the issue you are experiencing...",
                }
            ),
            "related_url": forms.URLInput(
                attrs={
                    "class": "hc-field",
                    "placeholder": "https://lumispixel.com/...",
                    "inputmode": "url",
                }
            ),
        }
        labels = {"related_url": "Related LumisPixel page"}

    def clean_category(self):
        category = self.cleaned_data.get("category")
        valid_categories = {value for value, _ in SupportTicket.Category.choices}
        if category not in valid_categories:
            raise forms.ValidationError("Choose a valid issue category.")
        return category

    def clean_description(self):
        description = self.cleaned_data["description"]
        if len(description) > 12000:
            raise forms.ValidationError("Please keep your description within 12,000 characters.")
        return description

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("subject") and cleaned.get("description"):
            # Do not copy potentially sensitive issue text into email subjects.
            label = dict(SupportTicket.Category.choices).get(cleaned.get("category"), "Support")
            cleaned["subject"] = f"{label} request"
        return cleaned
