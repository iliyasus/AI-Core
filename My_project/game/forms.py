from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Profession


class RegistrationForm(UserCreationForm):
    """Форма регистрации с именем персонажа и выбором стартовой профессии."""

    first_name = forms.CharField(max_length=150, label="Имя", required=True)
    profession = forms.ChoiceField(choices=Profession.choices, label="Стартовая профессия")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "profession")

    def save(self, commit=True):
        """Добавляет имя персонажа к стандартному Django-пользователю."""
        user = super().save(commit=False)
        user.first_name = self.cleaned_data["first_name"]
        if commit:
            user.save()
            self.save_m2m()
        return user
