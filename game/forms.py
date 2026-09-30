from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


class SignupForm(UserCreationForm):
    email = forms.EmailField(
        label="Adresse email", widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )
    adult = forms.BooleanField(label="J'ai au moins 18 ans et j'accepte les règles du jeu.")

    class Meta:
        model = User
        fields = ("email", "password1", "password2")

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
        return User.objects.create_user(self.cleaned_data["email"], self.cleaned_data["password1"])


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
        label="Je comprends que ma collection et mes crédits seront supprimés définitivement."
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Mot de passe incorrect.")
        return password
