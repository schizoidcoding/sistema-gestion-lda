"""Formulario de agentes docentes (RN-01, RN-02)."""
from django import forms
from django.core.exceptions import ValidationError
from ..validators import validar_dni, validar_cuil, validar_telefono
from ..models import Agente


class AgenteForm(forms.ModelForm):
    class Meta:
        model = Agente
        fields = [
            "dni", "legajo", "apellido", "nombre", "sexo",
            "cuil", "email", "telefono",
            "max_horas_semanales", "activo"
        ]
        widgets = {
            "dni": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. 28456123 (Sin puntos)"}),
            "legajo": forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. LEG-0101"}),
            "apellido": forms.TextInput(attrs={"class": "form-control", "placeholder": "Apellido(s)"}),
            "nombre": forms.TextInput(attrs={"class": "form-control", "placeholder": "Nombre(s)"}),
            "sexo": forms.Select(attrs={"class": "form-select"}),
            "cuil": forms.TextInput(attrs={"class": "form-control", "placeholder": "20-xxxxxxxx-x"}),
            "email": forms.EmailInput(attrs={"class": "form-control", "placeholder": "correo@iesetyfp.edu.ar"}),
            "telefono": forms.TextInput(attrs={"class": "form-control", "placeholder": "3624-xxxxxx"}),
            "max_horas_semanales": forms.NumberInput(attrs={"class": "form-control", "value": 30, "min": 1}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["legajo"].required = False
        self.fields["sexo"].required = False
        self.fields["max_horas_semanales"].required = False
        self.fields["cuil"].required = False
        self.fields["email"].required = False
        self.fields["telefono"].required = False
        self.fields["activo"].required = False
        if not self.is_bound and (not self.instance or not self.instance.pk):
            self.initial.setdefault("activo", True)
            self.initial.setdefault("max_horas_semanales", 30)
            self.initial.setdefault("sexo", "M")

    def clean_dni(self):
        dni = validar_dni(self.cleaned_data.get("dni", ""))
        qs = Agente.objects.filter(dni=dni)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(f"Ya existe un docente registrado con el DNI {dni}.")
        return dni

    def clean_cuil(self):
        return validar_cuil(self.cleaned_data.get("cuil"))

    def clean_telefono(self):
        return validar_telefono(self.cleaned_data.get("telefono"))

    def clean_legajo(self):
        legajo = " ".join(str(self.cleaned_data.get("legajo", "")).split()).upper()
        if not legajo:
            if self.instance and self.instance.pk and self.instance.legajo:
                return self.instance.legajo
            dni = str(self.cleaned_data.get("dni", "") or "")
            legajo = f"LEG-{dni}" if dni else "S/L"
        qs = Agente.objects.filter(legajo=legajo)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(f"Ya existe un docente registrado con el Legajo {legajo}.")
        return legajo

    def clean_sexo(self):
        sexo = self.cleaned_data.get("sexo")
        if not sexo:
            if self.instance and self.instance.pk and self.instance.sexo:
                return self.instance.sexo
            return "M"
        return sexo

    def clean_max_horas_semanales(self):
        hs = self.cleaned_data.get("max_horas_semanales")
        if hs is None or hs == "":
            if self.instance and self.instance.pk and self.instance.max_horas_semanales:
                return self.instance.max_horas_semanales
            return 30
        try:
            val = int(hs)
            if val <= 0:
                raise ValidationError("El tope máximo semanal debe ser un número entero positivo.")
            return val
        except (ValueError, TypeError):
            raise ValidationError("El tope de horas debe ser un número entero válido.")
