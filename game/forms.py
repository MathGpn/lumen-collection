from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.validators import RegexValidator

from .models import OwnedCreature, User
from .progression import REFUGE_CAPACITY, REFUGE_DECORATIONS, REFUGE_THEMES


class NicknameForm(forms.ModelForm):
    nickname = forms.CharField(
        label="Pseudo",
        min_length=3,
        max_length=24,
        validators=[
            RegexValidator(
                r"^[a-zA-Z0-9_\-]+$", "Utilise des lettres, chiffres, tirets ou underscores."
            )
        ],
        help_text="3 à 24 caractères. Ce pseudo sera visible par les autres joueurs.",
        widget=forms.TextInput(attrs={"autocomplete": "nickname"}),
    )

    class Meta:
        model = User
        fields = ("nickname",)

    def clean_nickname(self):
        nickname = self.cleaned_data["nickname"].strip()
        if User.objects.filter(nickname__iexact=nickname).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Ce pseudo est déjà utilisé.")
        return nickname


class SignupForm(UserCreationForm, NicknameForm):
    email = forms.EmailField(
        label="Adresse email", widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )
    adult = forms.BooleanField(label="J'ai au moins 18 ans et j'accepte les règles du jeu.")
    analytics_consent = forms.BooleanField(
        required=False,
        label="J'autorise les statistiques d'utilisation facultatives pour améliorer le jeu.",
        help_text=(
            "PostHog reçoit des actions de jeu avec un identifiant pseudonyme, "
            "sans ton email. Tu peux changer ce choix dans ton compte."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not settings.POSTHOG_ENABLED:
            self.fields.pop("analytics_consent")

    class Meta:
        model = User
        fields = ("email", "nickname", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "Cette adresse est déjà utilisée. Connecte-toi ou récupère ton mot de passe."
            )
        return email

    def save(self, commit=True):
        if not commit:
            return super().save(commit=False)
        return User.objects.create_user(
            self.cleaned_data["email"],
            self.cleaned_data["password1"],
            nickname=self.cleaned_data["nickname"],
            analytics_consent=self.cleaned_data.get("analytics_consent", False),
        )


class AnalyticsConsentForm(forms.Form):
    analytics_consent = forms.BooleanField(
        required=False,
        label="Autoriser les statistiques d'utilisation facultatives",
    )


class EmailAuthenticationForm(AuthenticationForm):
    username = forms.EmailField(
        label="Adresse email", widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        label="Mot de passe actuel",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    confirm = forms.BooleanField(
        label="Je comprends que ma collection, mes éclats et mes crédits seront supprimés."
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Mot de passe incorrect.")
        return password


class CompanionChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.creature.name} · {obj.creature.get_rarity_display()}"


class RefugeForm(forms.Form):
    name = forms.CharField(label="Nom du refuge", max_length=60)
    theme = forms.ChoiceField(label="Ambiance")
    decoration = forms.ChoiceField(label="Décoration")

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        collection = OwnedCreature.objects.filter(user=user).select_related("creature")
        discovered = collection.count()
        self.fields["theme"].choices = [
            (value, label) for value, label, n in REFUGE_THEMES if discovered >= n
        ]
        self.fields["decoration"].choices = [
            (value, label) for value, label, n in REFUGE_DECORATIONS if discovered >= n
        ]
        for position in range(1, REFUGE_CAPACITY + 1):
            occupied_elsewhere = [
                value
                for key, value in self.initial.items()
                if key.startswith("slot_") and key != f"slot_{position}" and value
            ]
            self.fields[f"slot_{position}"] = CompanionChoiceField(
                queryset=(
                    collection if self.is_bound else collection.exclude(pk__in=occupied_elsewhere)
                ).order_by("creature__number"),
                label=f"Emplacement {position}",
                required=False,
                empty_label="Laisser libre",
            )

    def clean(self):
        data = super().clean()
        selected = [
            data[f"slot_{i}"] for i in range(1, REFUGE_CAPACITY + 1) if data.get(f"slot_{i}")
        ]
        if len(selected) != len({item.pk for item in selected}):
            raise forms.ValidationError("Chaque esprit peut occuper un seul emplacement.")
        return data
