"""Designaciones, franjas horarias y suplencias."""
from django import forms
from django.db.models import Q
from django.core.exceptions import ValidationError
from datetime import date
from ..utils import parse_id
from ..models import Agente, Materia, Designacion, HorarioDesignacion, Suplencia, Cargo
from ..services.horarios import HorarioService


DIAS_HABILES = [d for d in Designacion.DIAS_SEMANA if d[0] not in ("Sábado", "Domingo")]


DIAS_HABILES_NOMBRES = {d[0] for d in DIAS_HABILES}


class DesignacionForm(forms.ModelForm):
    dia_semana = forms.ChoiceField(
        choices=[("", "-- Sin definir (especificado en franjas) --")] + DIAS_HABILES,
        required=False,
        widget=forms.Select(attrs={"class": "form-select"})
    )
    hora_inicio = forms.CharField(
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "18:30"})
    )
    hora_fin = forms.CharField(
        max_length=10,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "21:00"})
    )
    horas_catedra = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 10})
    )

    class Meta:
        model = Designacion
        fields = [
            "agente", "materia", "cargo", "cargo_codigo", "situacion_revista",
            "instrumento_legal", "vigencia_desde", "vigencia_hasta",
            "activo", "observaciones",
            "dia_semana", "hora_inicio", "hora_fin", "horas_catedra"
        ]
        widgets = {
            "agente": forms.Select(attrs={"class": "form-select", "id": "id_agente"}),
            "materia": forms.Select(attrs={"class": "form-select", "id": "id_materia"}),
            "cargo": forms.Select(attrs={"class": "form-select", "id": "id_cargo"}),
            "cargo_codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "Código numérico (ej. 101)", "inputmode": "numeric", "pattern": "[0-9]*"}),
            "situacion_revista": forms.Select(attrs={"class": "form-select", "id": "id_situacion_revista", "onchange": "actualizarVisibilidadSuplencia()"}),
            "instrumento_legal": forms.TextInput(attrs={"class": "form-control", "placeholder": "Res. N° ... / Disp. N° ..."}),
            "vigencia_desde": forms.TextInput(attrs={"class": "form-control", "value": "SIN INICIO"}),
            "vigencia_hasta": forms.TextInput(attrs={"class": "form-control", "value": "SIN TERMINO"}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cargo_codigo"].required = False
        # Cambio 8: el cargo se elige de la lista (CRUD de cargos); solo los activos (más el ya asignado).
        qs_cargos = Cargo.objects.filter(activo=True)
        if self.instance and self.instance.pk and self.instance.cargo_id:
            qs_cargos = Cargo.objects.filter(Q(activo=True) | Q(pk=self.instance.cargo_id))
        self.fields["cargo"].queryset = qs_cargos
        self.fields["cargo"].required = False
        self.fields["cargo"].empty_label = "— Sin especificar —"
        if "materia" in self.fields:
            # Solo materias activas (más la ya asignada, para poder editar designaciones históricas)
            actual_id = self.instance.materia_id if (self.instance and self.instance.pk) else None
            self.fields["materia"].queryset = Materia.objects.filter(
                Q(activo=True) | Q(pk=actual_id)
            ).select_related("carrera")
            self.fields["materia"].label_from_instance = lambda obj: (
                f"{obj.nombre} [{obj.carrera.codigo} - {obj.carrera.nombre}]"
                + (f" (Plan: {obj.carrera.resolucion})" if obj.carrera and obj.carrera.resolucion else "")
            )

    def clean_cargo_codigo(self):
        valor = str(self.cleaned_data.get("cargo_codigo") or "").strip()
        actual = self.instance.cargo_codigo if (self.instance and self.instance.pk) else ""
        if not valor:
            return actual or "0"
        if valor == actual:
            return valor  # valor heredado (puede ser el texto legado); no se obliga a cambiarlo
        if not valor.isdigit():
            raise ValidationError("El cargo o código debe ser un valor numérico (solo dígitos, sin negativos).")
        return valor

    def clean_dia_semana(self):
        dia = self.cleaned_data.get("dia_semana")
        if dia and dia not in DIAS_HABILES_NOMBRES:
            raise ValidationError("Solo se pueden asignar días hábiles (lunes a viernes).")
        return dia

    def clean(self):
        cleaned_data = super().clean()
        agente = cleaned_data.get("agente")
        horas = cleaned_data.get("horas_catedra") or 0
        activo = cleaned_data.get("activo")

        # El código numérico acompaña al cargo elegido.
        cargo = cleaned_data.get("cargo")
        if cargo:
            cleaned_data["cargo_codigo"] = cargo.codigo

        if agente and activo and horas > 0:
            excluir_id = self.instance.pk if self.instance and self.instance.pk else None
            valido, msg = agente.validar_tope_horas(nuevas_horas=horas, excluir_designacion_id=excluir_id)
            if not valido:
                raise ValidationError(msg)
        return cleaned_data


class HorarioDesignacionForm(forms.ModelForm):
    class Meta:
        model = HorarioDesignacion
        fields = ["dia_semana", "hora_inicio", "hora_fin", "horas_catedra", "activo"]
        widgets = {
            "dia_semana": forms.Select(attrs={"class": "form-select form-select-sm"}),
            "hora_inicio": forms.TimeInput(attrs={"class": "form-control form-control-sm", "type": "time"}),
            "hora_fin": forms.TimeInput(attrs={"class": "form-control form-control-sm", "type": "time"}),
            "horas_catedra": forms.NumberInput(attrs={"class": "form-control form-control-sm text-center", "min": 1, "max": 10}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["dia_semana"].choices = [("", "---------")] + DIAS_HABILES

    def clean_dia_semana(self):
        dia = self.cleaned_data.get("dia_semana")
        if dia and dia not in DIAS_HABILES_NOMBRES:
            raise ValidationError("Solo se pueden asignar días hábiles (lunes a viernes).")
        return dia

    def has_changed(self):
        if self.empty_permitted:
            dia = self.data.get(self.add_prefix("dia_semana"))
            if not dia:
                return False
        return super().has_changed()

    def clean(self):
        cleaned_data = super().clean()
        hi = cleaned_data.get("hora_inicio")
        hf = cleaned_data.get("hora_fin")
        horas = cleaned_data.get("horas_catedra")
        is_delete = cleaned_data.get("DELETE", False)

        if not is_delete:
            if hi and hf and hf <= hi:
                raise ValidationError("La hora de fin debe ser posterior a la hora de inicio.")
            if horas is not None and horas <= 0:
                raise ValidationError("Las horas cátedra deben ser un número positivo mayor a cero.")
        return cleaned_data


class BaseHorarioFormSet(forms.BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and self.instance.horarios.exists():
            self.extra = 0

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        horarios_activos = []
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get("DELETE", False):
                continue
            if form.cleaned_data.get("activo", True):
                horarios_activos.append(form.cleaned_data)

        # Validar superposición interna entre franjas
        valido, msg = HorarioService.validar_superposicion_franjas(horarios_activos)
        if not valido:
            raise ValidationError(msg)


HorarioFormSet = forms.inlineformset_factory(
    Designacion,
    HorarioDesignacion,
    form=HorarioDesignacionForm,
    formset=BaseHorarioFormSet,
    extra=1,
    can_delete=True
)


class SuplenciaForm(forms.ModelForm):
    class Meta:
        model = Suplencia
        fields = [
            "designacion_cubierta", "motivo", "fecha_desde", "fecha_hasta",
            "instrumento_legal", "observaciones", "activo"
        ]
        widgets = {
            "designacion_cubierta": forms.Select(attrs={"class": "form-select", "id": "id_designacion_cubierta"}),
            "motivo": forms.Select(attrs={"class": "form-select", "id": "id_suplencia_motivo", "onchange": "actualizarMotivoSuplencia()"}),
            "fecha_desde": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "fecha_hasta": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "instrumento_legal": forms.TextInput(attrs={"class": "form-control", "placeholder": "Disp. N° ... / Res. N° ..."}),
            "observaciones": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        # Los ids pueden venir de parámetros de la petición: se saneaban antes de filtrar
        materia_id = parse_id(kwargs.pop("materia_id", None))
        excluir_agente_id = parse_id(kwargs.pop("excluir_agente_id", None))
        super().__init__(*args, **kwargs)
        self.fields["designacion_cubierta"].required = False
        qs = Designacion.objects.filter(activo=True, situacion_revista__in=["TIT", "INT"]).select_related("agente", "materia")
        if materia_id:
            qs = qs.filter(materia_id=materia_id)
        if excluir_agente_id:
            qs = qs.exclude(agente_id=excluir_agente_id)
        self.fields["designacion_cubierta"].queryset = qs


class AsignarSuplenciaForm(forms.Form):
    docente_suplente = forms.ModelChoiceField(
        queryset=Agente.objects.filter(activo=True).order_by("apellido", "nombre"),
        label="Docente Suplente (Personal Activo)",
        empty_label="-- Seleccionar Docente que Asumirá la Suplencia --",
        widget=forms.Select(attrs={
            "class": "form-select fw-semibold",
            "id": "id_docente_suplente",
            "onchange": "actualizarPreviewSuplencia()"
        })
    )
    designacion_cubierta = forms.ModelChoiceField(
        queryset=Designacion.objects.filter(
            activo=True,
            situacion_revista__in=["TIT", "INT"]
        ).select_related("agente", "materia", "materia__carrera").prefetch_related("horarios").order_by("agente__apellido", "materia__nombre"),
        label="Cátedra / Docente a Suplantar (Titular o Interino)",
        empty_label="-- Seleccionar Cátedra Activa a Cubrir --",
        widget=forms.Select(attrs={
            "class": "form-select fw-semibold",
            "id": "id_designacion_cubierta",
            "onchange": "actualizarPreviewSuplencia()"
        })
    )
    motivo = forms.ChoiceField(
        choices=Suplencia.MOTIVO_CHOICES,
        initial="LICENCIA",
        label="Causal o Motivo de la Cobertura",
        widget=forms.Select(attrs={"class": "form-select", "id": "id_motivo"})
    )
    fecha_desde = forms.DateField(
        initial=date.today,
        label="Fecha Desde (Inicio de Suplencia)",
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date", "id": "id_fecha_desde"})
    )
    fecha_hasta = forms.DateField(
        required=False,
        label="Fecha Hasta (Fin de Suplencia)",
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date", "id": "id_fecha_hasta"})
    )
    sin_termino = forms.BooleanField(
        required=False,
        initial=True,
        label="Sin término fijado (vigencia SIN TERMINO)",
        widget=forms.CheckboxInput(attrs={
            "class": "form-check-input",
            "id": "id_sin_termino",
            "onchange": "toggleFechaHasta()"
        })
    )
    instrumento_legal = forms.CharField(
        required=False,
        label="Instrumento Legal de Designación",
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Ej: Disp. N° 045/26 o Res. Ministerial N° 1022/26"
        })
    )
    observaciones = forms.CharField(
        required=False,
        label="Observaciones Institucionales",
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 3,
            "placeholder": "Detalle administrativo de la cobertura, reemplazo o motivo pedagógico..."
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["designacion_cubierta"].label_from_instance = lambda obj: (
            f"{obj.agente.nombre_completo} (DNI: {obj.agente.dni}) · {obj.materia.nombre} "
            f"({obj.materia.carrera.codigo}) · {obj.resumen_horarios} ({obj.total_horas_semanales} hs) [{obj.situacion_revista}]"
        )
        self.fields["docente_suplente"].label_from_instance = lambda ag: (
            f"{ag.nombre_completo} (DNI: {ag.dni}) · {ag.horas_activas_semanales} hs activas / {ag.max_horas_semanales} hs tope"
        )

    def clean(self):
        cleaned_data = super().clean()
        docente_suplente = cleaned_data.get("docente_suplente")
        designacion_cubierta = cleaned_data.get("designacion_cubierta")
        fecha_desde = cleaned_data.get("fecha_desde")
        fecha_hasta = cleaned_data.get("fecha_hasta")
        sin_termino = cleaned_data.get("sin_termino")

        if not docente_suplente:
            self.add_error("docente_suplente", "Debe seleccionar el docente suplente.")
            return cleaned_data

        if not designacion_cubierta:
            self.add_error("designacion_cubierta", "Debe seleccionar la cátedra titular o interina a suplantar.")
            return cleaned_data

        # 1. Bloqueo de auto-suplencia (el docente suplente no puede ser el mismo de la designación suplantada)
        if docente_suplente.id == designacion_cubierta.agente_id:
            self.add_error(
                "docente_suplente",
                f"Incompatibilidad institucional: El docente {docente_suplente.nombre_completo} es el titular/interino de esta cátedra y no puede auto-suplirse."
            )

        # 2. Coherencia de fechas
        if not sin_termino and fecha_desde and fecha_hasta:
            if fecha_hasta < fecha_desde:
                self.add_error("fecha_hasta", "La fecha 'Hasta' no puede ser anterior a la fecha 'Desde'.")

        # 3. Validar tope de 30 hs semanales y superposición horaria
        franjas = []
        horarios_activos = designacion_cubierta.horarios.filter(activo=True)
        if horarios_activos.exists():
            for h in horarios_activos:
                franjas.append({
                    "dia_semana": h.dia_semana,
                    "hora_inicio": h.hora_inicio,
                    "hora_fin": h.hora_fin,
                    "horas_catedra": h.horas_catedra,
                })
            total_horas_cubiertas = sum(h.horas_catedra for h in horarios_activos)
        else:
            franjas.append({
                "dia_semana": designacion_cubierta.dia_semana,
                "hora_inicio": designacion_cubierta.hora_inicio or "18:30",
                "hora_fin": designacion_cubierta.hora_fin or "21:00",
                "horas_catedra": designacion_cubierta.horas_catedra or 0,
            })
            total_horas_cubiertas = designacion_cubierta.horas_catedra or 0

        # Validar tope de 30 hs semanales
        valido_tope, msg_tope = HorarioService.validar_tope_semanal(docente_suplente, total_horas_cubiertas)
        if not valido_tope:
            self.add_error("docente_suplente", msg_tope)

        # Validar no superposición horaria con otras cátedras activas del suplente
        valido_superp, msg_superp = HorarioService.validar_superposicion_franjas(franjas, docente=docente_suplente)
        if not valido_superp:
            self.add_error("designacion_cubierta", msg_superp)

        return cleaned_data
