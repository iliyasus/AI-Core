from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import Profession


class RegistrationForm(UserCreationForm):
    """Форма регистрации с именем персонажа и выбором стартовой профессии."""

    first_name = forms.CharField(max_length=150, label="Имя", required=True)
    last_name = forms.CharField(max_length=150, label="Фамилия", required=False)
    profession = forms.ChoiceField(choices=Profession.choices, label="Стартовая профессия")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "profession")

    def save(self, commit=True):
        """Добавляет имя и фамилию к стандартному Django-пользователю."""
        user = super().save(commit=False)
        user.first_name = self.cleaned_data["first_name"]
        user.last_name = self.cleaned_data["last_name"]
        if commit:
            user.save()
            self.save_m2m()
        return user
