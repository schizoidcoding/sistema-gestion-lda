"""Recepción de formularios físicos de justificación."""
from django import forms
from django.core.exceptions import ValidationError
from ..validators import validar_certificado
from ..models import Agente, TipoLicencia


class RecepcionFormularioFisicoForm(forms.Form):
    ESTADO_CHOICES = [
        ("LIC", "Licencia Médica o Especial (LIC)"),
        ("P", "Permiso Particular o Asunto Propio (P)"),
        ("LT", "Largo Tratamiento (LT)"),
    ]

    formulario_numero = forms.CharField(
        max_length=50,
        required=True,
        label="N° Formulario Físico / Certificado",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Ej. F-1049/2026"})
    )
    estado = forms.ChoiceField(
        choices=ESTADO_CHOICES,
        initial="LIC",
        label="Conversión de Estado",
        widget=forms.Select(attrs={"class": "form-select", "id": "id_estado"})
    )
    tipo_licencia = forms.ModelChoiceField(
        queryset=TipoLicencia.objects.filter(activo=True).order_by("hoja", "articulo"),
        required=True,
        label="Artículo / Tipo de Licencia Normativo",
        widget=forms.Select(attrs={"class": "form-select", "id": "id_tipo_licencia"})
    )
    suplente = forms.ModelChoiceField(
        queryset=Agente.objects.filter(activo=True).order_by("apellido", "nombre"),
        required=False,
        label="Docente Suplente que Cubrirá la Cátedra",
        empty_label="-- Sin Suplente Designado / Cátedra sin cobertura --",
        widget=forms.Select(attrs={"class": "form-select", "id": "id_suplente"})
    )
    adjunto_certificado = forms.FileField(
        required=False,
        label="Adjuntar Certificado / Formulario Escaneado (PDF, JPG o PNG, máx. 5 MB)",
        widget=forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png"})
    )
    observaciones = forms.CharField(
        required=False,
        label="Observaciones Institucionales",
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Motivo, diagnóstico o constancia de recepción..."})
    )
    fecha_desde = forms.DateField(
        required=False,
        label="Fecha Desde",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"})
    )
    fecha_hasta = forms.DateField(
        required=False,
        label="Fecha Hasta",
        widget=forms.DateInput(attrs={"type": "date", "class": "form-control"})
    )
    formulario_original = forms.CharField(
        required=False,
        widget=forms.HiddenInput()
    )

    def __init__(self, *args, titular_agente=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.titular_agente = titular_agente
        if titular_agente:
            self.fields["suplente"].queryset = Agente.objects.filter(activo=True).exclude(pk=titular_agente.pk).order_by("apellido", "nombre")

    def clean_adjunto_certificado(self):
        return validar_certificado(self.cleaned_data.get("adjunto_certificado"))

    def clean_suplente(self):
        suplente = self.cleaned_data.get("suplente")
        if suplente and self.titular_agente and suplente.pk == self.titular_agente.pk:
            raise ValidationError("Un docente no puede suplirse a sí mismo en su propia cátedra.")
        return suplente

    def clean(self):
        cleaned_data = super().clean()
        f_desde = cleaned_data.get("fecha_desde")
        f_hasta = cleaned_data.get("fecha_hasta")
        if f_desde and f_hasta and f_desde > f_hasta:
            self.add_error("fecha_hasta", "La fecha 'Desde' no puede ser posterior a la fecha 'Hasta'.")
        return cleaned_data
