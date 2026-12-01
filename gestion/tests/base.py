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


class SIGETBaseTestCase(TestCase):
    """Datos comunes (usuario Administración, carrera, materias y licencias)."""

    def setUp(self):
        # Crear usuario de prueba
        self.user = User.objects.create_user(username="testadmin", password="password123")
        # RF-19: el usuario de pruebas opera con el rol Administración (acceso total)
        self.user.groups.add(Group.objects.get_or_create(name="Administración")[0])

        # Crear Carrera y Materias
        self.carrera = Carrera.objects.create(codigo="TEC-DS", nombre="Tecnicatura Superior en Desarrollo de Software")
        self.materia1 = Materia.objects.create(carrera=self.carrera, nombre="Programación III", anio_cursada=3, horas_semanales=4)
        self.materia2 = Materia.objects.create(carrera=self.carrera, nombre="Bases de Datos II", anio_cursada=2, horas_semanales=5)

        # Crear Tipos de Licencia oficiales (Hojas 1 y 2)
        self.lic_injustificada = TipoLicencia.objects.create(
            hoja=1,
            hoja_nombre="Inasistencias",
            codigo="I",
            articulo="Inasistencia Injustificada",
            nombre="Falta injustificada sin aviso",
            cuadro_destino="IL-01",
            es_medica=False,
            tope_anual_dias=10,
            activo=True
        )
        self.lic_medica = TipoLicencia.objects.create(
            hoja=1,
            hoja_nombre="Licencias Médicas",
            codigo="114A",
            articulo="Art. 44 Inc. a",
            nombre="Enfermedad de Corto Tratamiento",
            cuadro_destino="IL-02",
            es_medica=True,
            tope_anual_dias=30,
            activo=True
        )

    def _dar_catedra_toda_la_semana(self, docente):
        """Cátedra de lunes a viernes: la grilla diaria solo lista docentes con cátedra ese día."""
        desig = Designacion.objects.create(agente=docente, materia=self.materia1, situacion_revista="TIT", activo=True)
        for dia in ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes"):
            HorarioDesignacion.objects.create(designacion=desig, dia_semana=dia, hora_inicio=time(18, 30),
                                              hora_fin=time(20, 0), horas_catedra=2, activo=True)
        return desig
