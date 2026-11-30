from django import forms

from .models import Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = [
            "full_name", "email", "phone", "address", "city",
            "postal_code", "country", "payment_method", "notes",
        ]
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name", "placeholder": "Full name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel", "placeholder": "+92 300 1234567", "inputmode": "tel"}),
            "address": forms.TextInput(attrs={"autocomplete": "street-address", "placeholder": "Street address, apartment, suite"}),
            "city": forms.TextInput(attrs={"autocomplete": "address-level2", "placeholder": "City"}),
            "postal_code": forms.TextInput(attrs={"autocomplete": "postal-code", "placeholder": "Postal code"}),
            "country": forms.TextInput(attrs={"autocomplete": "country-name"}),
            "payment_method": forms.RadioSelect,
            "notes": forms.Textarea(attrs={"rows": 3, "placeholder": "Delivery notes (optional)"}),
        }

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 3:
            raise forms.ValidationError("Please enter your full name.")
        return name

    def clean_postal_code(self):
        code = self.cleaned_data["postal_code"].strip()
        if not code.replace(" ", "").replace("-", "").isalnum():
            raise forms.ValidationError("Enter a valid postal code.")
        return code
