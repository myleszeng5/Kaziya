import re

from django import forms
from django.contrib.auth import authenticate
from django.forms import PasswordInput

from .models import User, CandidatProfile, Annonce


PHONE_PATTERN = re.compile(r"^\+243[0-9]{9}$")


def normalize_phone(raw):
    if not raw:
        return ""
    cleaned = re.sub(r"[\s\-\.\(\)]", "", raw.strip())
    if cleaned.startswith("0"):
        cleaned = "+243" + cleaned[1:]
    elif cleaned.startswith("243"):
        cleaned = "+" + cleaned
    elif cleaned.startswith("+243"):
        pass
    else:
        cleaned = "+243" + cleaned
    return cleaned


class InscriptionCandidatForm(forms.Form):
    full_name = forms.CharField(
        max_length=150,
        label="Nom complet",
        widget=forms.TextInput(attrs={"placeholder": "Ex : Jean Mukendi", "autocomplete": "name"}),
    )
    phone = forms.CharField(
        max_length=20,
        label="Numéro WhatsApp",
        widget=forms.TextInput(attrs={"placeholder": "+243970000000", "inputmode": "tel"}),
    )
    password = forms.CharField(
        label="Code PIN (4 chiffres minimum)",
        widget=PasswordInput(attrs={"placeholder": "••••", "inputmode": "numeric"}),
        min_length=4,
    )
    password_confirm = forms.CharField(
        label="Confirmer le code PIN",
        widget=PasswordInput(attrs={"placeholder": "••••", "inputmode": "numeric"}),
    )
    ville = forms.ChoiceField(choices=CandidatProfile.VILLE_CHOICES, label="Ville")
    metier = forms.ChoiceField(choices=CandidatProfile.METIER_CHOICES, label="Métier")
    annees_experience = forms.IntegerField(
        min_value=0,
        max_value=50,
        label="Années d'expérience",
        widget=forms.NumberInput(attrs={"placeholder": "5"}),
    )
    disponibilite = forms.ChoiceField(
        choices=CandidatProfile.DISPONIBILITE_CHOICES, label="Disponibilité"
    )
    presentation = forms.CharField(
        required=False,
        max_length=600,
        label="Présentation courte",
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Chantiers réalisés, engins conduits, certifications..."}
        ),
    )

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data.get("phone"))
        if not PHONE_PATTERN.match(phone):
            raise forms.ValidationError("Format attendu : +243XXXXXXXXX.")
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("Ce numéro est déjà enregistré. Connectez-vous plutôt.")
        return phone

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password")
        p2 = cleaned.get("password_confirm")
        if p1 and p2 and p1 != p2:
            self.add_error("password_confirm", "Les deux codes ne correspondent pas.")
        return cleaned


class InscriptionEntrepriseForm(forms.Form):
    company_name = forms.CharField(
        max_length=150,
        label="Raison sociale",
        widget=forms.TextInput(attrs={"placeholder": "Ex : Katanga Mining Services SARL"}),
    )
    full_name = forms.CharField(
        max_length=150,
        label="Nom du responsable",
        widget=forms.TextInput(attrs={"placeholder": "Ex : Patrick Ilunga"}),
    )
    phone = forms.CharField(
        max_length=20,
        label="Numéro WhatsApp",
        widget=forms.TextInput(attrs={"placeholder": "+243970000000", "inputmode": "tel"}),
    )
    password = forms.CharField(
        label="Mot de passe",
        widget=PasswordInput(attrs={"placeholder": "••••••", "inputmode": "numeric"}),
        min_length=4,
    )
    password_confirm = forms.CharField(
        label="Confirmer le mot de passe",
        widget=PasswordInput(attrs={"placeholder": "••••••", "inputmode": "numeric"}),
    )

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data.get("phone"))
        if not PHONE_PATTERN.match(phone):
            raise forms.ValidationError("Format attendu : +243XXXXXXXXX.")
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError("Ce numéro est déjà enregistré. Connectez-vous plutôt.")
        return phone

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password")
        p2 = cleaned.get("password_confirm")
        if p1 and p2 and p1 != p2:
            self.add_error("password_confirm", "Les deux mots de passe ne correspondent pas.")
        return cleaned


class ConnexionForm(forms.Form):
    phone = forms.CharField(
        max_length=20,
        label="Numéro WhatsApp",
        widget=forms.TextInput(attrs={"placeholder": "+243970000000", "inputmode": "tel"}),
    )
    password = forms.CharField(
        label="Code PIN / Mot de passe",
        widget=PasswordInput(attrs={"placeholder": "••••", "inputmode": "numeric"}),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data.get("phone"))
        if not PHONE_PATTERN.match(phone):
            raise forms.ValidationError("Format attendu : +243XXXXXXXXX.")
        return phone

    def clean(self):
        cleaned = super().clean()
        phone = cleaned.get("phone")
        password = cleaned.get("password")
        if phone and password:
            user = authenticate(self.request, phone=phone, password=password)
            if user is None:
                raise forms.ValidationError("Numéro ou code incorrect. Vérifiez et réessayez.")
            cleaned["user"] = user
        return cleaned


class CandidatProfileForm(forms.ModelForm):
    class Meta:
        model = CandidatProfile
        fields = (
            "metier",
            "ville",
            "annees_experience",
            "disponibilite",
            "presentation",
            "document",
        )
        widgets = {
            "presentation": forms.Textarea(attrs={"rows": 3}),
            "annees_experience": forms.NumberInput(attrs={"min": 0, "max": 50}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        css = (
            "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 "
            "text-slate-900 focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-200"
        )
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} {css}".strip()


class AnnonceForm(forms.ModelForm):
    class Meta:
        model = Annonce
        fields = (
            "titre",
            "metier",
            "ville",
            "description",
            "nombre_postes",
            "salaire_indicatif",
            "date_debut",
        )
        widgets = {
            "description": forms.Textarea(
                attrs={"rows": 5, "placeholder": "Décrivez le poste, les engins, les conditions, le chantier..."}
            ),
            "date_debut": forms.DateInput(attrs={"type": "date"}),
            "nombre_postes": forms.NumberInput(attrs={"min": 1, "max": 500}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        css = (
            "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 "
            "text-slate-900 focus:border-amber-500 focus:outline-none focus:ring-2 focus:ring-amber-200"
        )
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} {css}".strip()