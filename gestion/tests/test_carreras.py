from django.test import TestCase
from django.core.exceptions import ValidationError
from django.contrib.auth.models import User, Group
from django.core.files.uploadedfile import SimpleUploadedFile
from datetime import date, time
from io import BytesIO
import openpyxl

from ..models import (
    Agente, Carrera, Materia, Designacion, HorarioDesignacion, Suplencia, TipoLicencia,
    Feriado, NovedadAsistencia, Disposicion, RenglonMensual, Auditoria
)
from ..forms import RecepcionFormularioFisicoForm, DesignacionForm
from ..services import (
    ProcesadorMensualService, ExportadorExcelService,
    CalculadorAlertasService, ImportadorCSVService, HorarioService,
    JustificacionService
)
from .base import SIGETBaseTestCase


class CarrerasTests(SIGETBaseTestCase):
    def test_carrera_create_edit_baja_auditoria_sin_typeerror(self):
        """Verifica que el alta, edición y baja lógica de Carrera funcionen sin TypeError en registrar_auditoria (RF-05, RN-03)."""
        self.client.login(username="testadmin", password="password123")

        # 1. Alta de Carrera
        resp_alta = self.client.post("/carreras/nueva/", data={
            "codigo": "TEC-RED",
            "nombre": "Tecnicatura Superior en Redes",
            "resolucion": "Res. 555/20 MECCyT",
            "duracion_anios": 3,
            "activo": "on",
        }, follow=True)
        self.assertEqual(resp_alta.status_code, 200)
        carrera = Carrera.objects.filter(codigo="TEC-RED").first()
        self.assertIsNotNone(carrera)
        self.assertEqual(carrera.nombre, "Tecnicatura Superior en Redes")

        # Validar auditoría de alta
        audit_alta = Auditoria.objects.filter(accion="ALTA_CARRERA", detalles__contains="TEC-RED").first()
        self.assertIsNotNone(audit_alta)

        # 2. Edición de Carrera
        resp_edit = self.client.post(f"/carreras/{carrera.pk}/editar/", data={
            "codigo": "TEC-RED",
            "nombre": "Tecnicatura Superior en Redes e Infraestructura",
            "resolucion": "Res. 555/20 MECCyT",
            "duracion_anios": 3,
            "activo": "on",
        }, follow=True)
        self.assertEqual(resp_edit.status_code, 200)
        carrera.refresh_from_db()
        self.assertEqual(carrera.nombre, "Tecnicatura Superior en Redes e Infraestructura")

        # Validar auditoría de modificación
        audit_edit = Auditoria.objects.filter(accion="MODIFICACION_CARRERA", detalles__contains="TEC-RED").first()
        self.assertIsNotNone(audit_edit)

        # 3. Baja Lógica de Carrera
        resp_baja = self.client.post(f"/carreras/{carrera.pk}/baja/", follow=True)
        self.assertEqual(resp_baja.status_code, 200)
        carrera.refresh_from_db()
        self.assertFalse(carrera.activo)

        # Validar auditoría de baja
        audit_baja = Auditoria.objects.filter(accion="BAJA_LOGICA_CARRERA", detalles__contains="TEC-RED").first()
        self.assertIsNotNone(audit_baja)
