"""Carreras, espacios curriculares, licencias y cargos."""
from django import forms
from django.db.models import Q
from django.core.exceptions import ValidationError
from ..models import Carrera, Materia, TipoLicencia, Cargo


class CarreraForm(forms.ModelForm):
    class Meta:
        model = Carrera
        fields = ["codigo", "nombre", "resolucion", "duracion_anios", "activo"]
        widgets = {
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "TEC-DS"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "resolucion": forms.TextInput(attrs={"class": "form-control", "placeholder": "Res. Ministerial N° ..."}),
            "duracion_anios": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 5}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["duracion_anios"].required = False
        if not self.is_bound and (not self.instance or not self.instance.pk):
            self.initial.setdefault("duracion_anios", 3)
            self.initial.setdefault("activo", True)

    def clean_duracion_anios(self):
        val = self.cleaned_data.get("duracion_anios")
        if val is None or val == "":
            return 3
        try:
            num = int(val)
            if num <= 0:
                raise ValidationError("La duración en años debe ser un número positivo.")
            if num > 5:
                raise ValidationError("La duración máxima de una carrera es de 5 años.")
            return num
        except (ValueError, TypeError):
            raise ValidationError("La duración en años debe ser un número entero.")


class MateriaForm(forms.ModelForm):
    class Meta:
        model = Materia
        fields = ["carrera", "carreras_adicionales", "codigo", "nombre", "anio_cursada", "horas_semanales", "activo"]
        widgets = {
            "carrera": forms.Select(attrs={"class": "form-select"}),
            "carreras_adicionales": forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "MAT-01"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "anio_cursada": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 5}),
            "horas_semanales": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Casillas: carreras activas (más las ya asociadas, para no perderlas al editar)
        asociadas = []
        if self.instance and self.instance.pk:
            asociadas = list(self.instance.carreras_adicionales.values_list("pk", flat=True))
        self.fields["carreras_adicionales"].queryset = Carrera.objects.filter(
            Q(activo=True) | Q(pk__in=asociadas)
        ).order_by("nombre")
        self.fields["carreras_adicionales"].required = False

    def clean_carreras_adicionales(self):
        extra = self.cleaned_data.get("carreras_adicionales")
        principal = self.cleaned_data.get("carrera")
        if extra is not None and principal is not None:
            return extra.exclude(pk=principal.pk)
        return extra

    def clean_anio_cursada(self):
        val = self.cleaned_data.get("anio_cursada")
        if val is None or val < 1:
            raise ValidationError("El año de cursada debe ser un número positivo.")
        return val

    def clean_horas_semanales(self):
        val = self.cleaned_data.get("horas_semanales")
        if val is None or val < 1:
            raise ValidationError("Las horas semanales deben ser un número positivo.")
        return val


# ======================================================================
# Cambios: nuevos artículos de licencia (ABM del nomenclador)
# ======================================================================
class TipoLicenciaForm(forms.ModelForm):
    class Meta:
        model = TipoLicencia
        fields = ["hoja", "hoja_nombre", "articulo", "codigo", "nombre",
                  "cuadro_destino", "es_medica", "tope_anual_dias", "activo"]
        widgets = {
            "hoja": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 6}),
            "hoja_nombre": forms.TextInput(attrs={"class": "form-control", "placeholder": "Hoja 3: Inasistencias y Permisos"}),
            "articulo": forms.TextInput(attrs={"class": "form-control", "placeholder": "Art. 114 p"}),
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "114P"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "cuadro_destino": forms.Select(attrs={"class": "form-select"}),
            "es_medica": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "tope_anual_dias": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_hoja(self):
        val = self.cleaned_data.get("hoja")
        if val is None or val < 1:
            raise ValidationError("La hoja debe ser un número positivo.")
        return val

    def clean_codigo(self):
        codigo = " ".join(str(self.cleaned_data.get("codigo", "")).split()).upper()
        if not codigo:
            raise ValidationError("El código es obligatorio.")
        qs = TipoLicencia.objects.filter(codigo__iexact=codigo)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(f"Ya existe una licencia con el código {codigo}.")
        return codigo

    def clean_tope_anual_dias(self):
        val = self.cleaned_data.get("tope_anual_dias")
        if val is not None and val < 1:
            raise ValidationError("El tope anual debe ser un número positivo.")
        return val


class CargoForm(forms.ModelForm):
    class Meta:
        model = Cargo
        fields = ["codigo", "nombre", "categoria", "activo"]
        widgets = {
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "101", "inputmode": "numeric", "pattern": "[0-9]*"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "categoria": forms.Select(attrs={"class": "form-select"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_codigo(self):
        codigo = str(self.cleaned_data.get("codigo") or "").strip()
        if not codigo.isdigit():
            raise ValidationError("El código de cargo debe ser numérico (solo dígitos, sin negativos).")
        qs = Cargo.objects.filter(codigo=codigo)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("Ya existe un cargo con ese código.")
        return codigo

    def clean_nombre(self):
        nombre = " ".join(str(self.cleaned_data.get("nombre") or "").split())
        if not nombre:
            raise ValidationError("El nombre es obligatorio.")
        qs = Cargo.objects.filter(nombre__iexact=nombre)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("Ya existe un cargo con ese nombre.")
        return nombre
