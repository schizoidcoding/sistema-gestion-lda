import os
from django import forms
from django.contrib.auth.models import Group, User
from django.contrib.auth.password_validation import validate_password
from django.db.models import Q
from django.core.exceptions import ValidationError
from datetime import date
from .utils import parse_id
from .validators import (
    validar_dni, validar_cuil, validar_telefono, validar_certificado,
)
from .permisos import GRUPO_ADMIN, GRUPO_BEDELIA, GRUPO_SECRETARIA
from .models import (
    Agente, Carrera, Materia, Designacion, HorarioDesignacion, Suplencia,
    TipoLicencia, NovedadAsistencia, Cargo
)
from .services.horarios import HorarioService

DIAS_HABILES = [d for d in Designacion.DIAS_SEMANA if d[0] not in ("Sábado", "Domingo")]
DIAS_HABILES_NOMBRES = {d[0] for d in DIAS_HABILES}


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
            "carreras_adicionales": forms.SelectMultiple(attrs={"class": "form-select", "size": 5}),
            "codigo": forms.TextInput(attrs={"class": "form-control", "placeholder": "MAT-01"}),
            "nombre": forms.TextInput(attrs={"class": "form-control"}),
            "anio_cursada": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 5}),
            "horas_semanales": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "activo": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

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


class ImportarCSVForm(forms.Form):
    EXTENSIONES_VALIDAS = {".csv", ".txt"}
    MAX_TAMANIO_BYTES = 5 * 1024 * 1024  # 5 MB

    archivo_csv = forms.FileField(
        label="Seleccionar Archivo CSV / TXT",
        widget=forms.ClearableFileInput(attrs={
            "class": "form-control",
            "accept": ".csv,.txt,text/csv,text/plain"
        })
    )

    def clean_archivo_csv(self):
        archivo = self.cleaned_data.get("archivo_csv")
        if not archivo:
            raise ValidationError("Debe seleccionar un archivo para importar.")

        nombre_archivo = archivo.name
        ext = os.path.splitext(nombre_archivo)[1].lower()

        if ext not in self.EXTENSIONES_VALIDAS:
            raise ValidationError(
                f"Extensión '{ext or 'sin extensión'}' no permitida. "
                f"Solo se admiten archivos estructurados .csv o .txt delimitados. "
                f"Archivos ejecutables, binarios o documentos (.exe, .pdf, .doc, .docx, .ppt, .pptx) son rechazados."
            )

        if archivo.size > self.MAX_TAMANIO_BYTES:
            max_mb = self.MAX_TAMANIO_BYTES / (1024 * 1024)
            actual_mb = archivo.size / (1024 * 1024)
            raise ValidationError(
                f"El archivo supera el tamaño máximo permitido de {max_mb:.0f} MB (tamaño actual: {actual_mb:.1f} MB)."
            )

        # Inspección rápida de los primeros bytes para detectar archivos binarios o bytes nulos (\x00)
        try:
            primer_chunk = archivo.read(2048)
            archivo.seek(0)
            if b"\x00" in primer_chunk:
                raise ValidationError(
                    "El archivo contiene caracteres binarios no permitidos (bytes nulos). "
                    "Asegúrese de subir un archivo de texto plano delimitado (.csv o .txt)."
                )
        except ValidationError:
            raise
        except Exception as e:
            archivo.seek(0)
            raise ValidationError(f"Error al verificar la estructura del archivo: {e}")

        return archivo


# ======================================================================
# P1-9 · Usuarios y roles (RF-19) — solo Administración
# ======================================================================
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
