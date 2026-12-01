"""Usuarios y roles (RF-19)."""
from django import forms
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from ..permisos import GRUPO_ADMIN, GRUPO_BEDELIA, GRUPO_SECRETARIA


ROL_CHOICES = [
    (GRUPO_BEDELIA, "Bedelía"),
    (GRUPO_SECRETARIA, "Secretaría"),
    (GRUPO_ADMIN, "Administración"),
]


def aplicar_rol(usuario, rol):
    """Deja al usuario en un único grupo de rol. Administración = acceso total
    (is_staff + is_superuser); Bedelía/Secretaría no entran a /admin/."""
    usuario.groups.clear()
    usuario.groups.add(Group.objects.get_or_create(name=rol)[0])
    es_admin = rol == GRUPO_ADMIN
    if usuario.is_staff != es_admin or usuario.is_superuser != es_admin:
        usuario.is_staff = es_admin
        usuario.is_superuser = es_admin
        usuario.save(update_fields=["is_staff", "is_superuser"])


class UsuarioBaseForm(forms.ModelForm):
    rol = forms.ChoiceField(choices=ROL_CHOICES, label="Rol institucional",
                            widget=forms.Select(attrs={"class": "form-select"}))

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "is_active"]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control", "autocomplete": "off"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }
        labels = {"username": "Usuario", "first_name": "Nombre(s)", "last_name": "Apellido(s)",
                  "email": "Correo electrónico", "is_active": "Usuario activo"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["email"].required = False


class UsuarioCrearForm(UsuarioBaseForm):
    password1 = forms.CharField(label="Contraseña", strip=False,
                                widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repetir contraseña", strip=False,
                                widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial.setdefault("is_active", True)
        self.initial.setdefault("rol", GRUPO_BEDELIA)

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif p1:
            candidato = User(username=data.get("username", ""), first_name=data.get("first_name", ""),
                             last_name=data.get("last_name", ""), email=data.get("email", ""))
            try:
                validate_password(p1, candidato)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return data

    def save(self, commit=True):
        usuario = super().save(commit=False)
        usuario.set_password(self.cleaned_data["password1"])
        if commit:
            usuario.save()
            aplicar_rol(usuario, self.cleaned_data["rol"])
        return usuario


class UsuarioEditarForm(UsuarioBaseForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and not self.is_bound:
            grupos = set(self.instance.groups.values_list("name", flat=True))
            if self.instance.is_superuser:
                grupos.add(GRUPO_ADMIN)
            for rol, _ in ROL_CHOICES:
                if rol in grupos:
                    self.initial["rol"] = rol
                    break

    def save(self, commit=True):
        usuario = super().save(commit=commit)
        if commit:
            aplicar_rol(usuario, self.cleaned_data["rol"])
        return usuario


class UsuarioPasswordForm(forms.Form):
    password1 = forms.CharField(label="Nueva contraseña", strip=False,
                                widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repetir contraseña", strip=False,
                                widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif p1:
            try:
                validate_password(p1, self.usuario)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return data
