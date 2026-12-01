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


class ReglasDominioTests(SIGETBaseTestCase):
    def test_rn01_dni_texto_preserva_ceros(self):
        """RN-01: El DNI debe almacenarse como TEXT y preservar ceros a la izquierda estrictamente."""
        agente = Agente.objects.create(
            dni="04812345",
            legajo="LEG-048",
            apellido="Gómez",
            nombre="Laura",
            situacion_revista_defecto="TIT"
        )
        agente.refresh_from_db()
        self.assertEqual(agente.dni, "04812345")
        self.assertTrue(agente.dni.startswith("0"))
        self.assertIsInstance(agente.dni, str)

    def test_tope_30_horas_semanales_validacion(self):
        """Valida que no se pueda asignar una designación que supere el tope institucional de 30 hs semanales."""
        agente = Agente.objects.create(dni="25111222", legajo="LEG-251", apellido="Pérez", nombre="Juan")
        
        # Asignar 20 horas en materia 1
        Designacion.objects.create(
            agente=agente,
            materia=self.materia1,
            dia_semana="Lunes",
            horas_catedra=20,
            activo=True
        )

        # Intentar asignar 15 horas más (20 + 15 = 35 > 30) mediante formulario
        form = DesignacionForm(data={
            "agente": agente.id,
            "materia": self.materia2.id,
            "cargo_codigo": "101",
            "situacion_revista": "TIT",
            "dia_semana": "Miércoles",
            "hora_inicio": "18:30",
            "hora_fin": "21:30",
            "horas_catedra": 15,
            "vigencia_desde": "SIN INICIO",
            "vigencia_hasta": "SIN TERMINO",
            "activo": True
        })
        self.assertFalse(form.is_valid())
        errors_str = str(form.errors)
        self.assertTrue("tope" in errors_str.lower() or "30" in errors_str)

    def test_rn06_asistencia_diaria_unicidad(self):
        """RN-06: Un agente no puede tener más de una novedad de asistencia para el mismo día."""
        agente = Agente.objects.create(dni="30111222", legajo="LEG-301", apellido="López", nombre="Ana")
        fecha_test = date(2026, 10, 14)

        NovedadAsistencia.objects.create(
            agente=agente,
            fecha=fecha_test,
            estado="PR",
            registrado_por=self.user
        )

        # Intentar duplicar la asistencia en la misma fecha debe fallar por unicidad
        with self.assertRaises(Exception):
            NovedadAsistencia.objects.create(
                agente=agente,
                fecha=fecha_test,
                estado="I",
                registrado_por=self.user
            )

    def test_validacion_anti_auto_suplencia(self):
        """Verifica que el titular no pueda ser seleccionado como su propio suplente."""
        titular = Agente.objects.create(dni="28444555", legajo="LEG-284", apellido="Benítez", nombre="Carlos")

        form = RecepcionFormularioFisicoForm(
            data={
                "estado": "LIC",
                "formulario_numero": "999",
                "tipo_licencia": self.lic_medica.id,
                "suplente": titular.id,  # Incompatible: mismo titular
            },
            titular_agente=titular
        )
        self.assertFalse(form.is_valid())
        self.assertIn("suplente", form.errors)

    def test_calculador_alertas(self):
        """Verifica el cálculo de alertas preventivas de inasistencias acumuladas."""
        docente = Agente.objects.create(dni="11222333", legajo="LEG-112", apellido="Ramírez", nombre="Estela")
        
        # Registrar 9 inasistencias (debería disparar Advertencia o Crítico)
        for d in range(1, 10):
            NovedadAsistencia.objects.create(
                agente=docente,
                fecha=date(2026, 5, d),
                estado="I",
                registrado_por=self.user
            )

        alertas = CalculadorAlertasService.obtener_alertas_docentes(2026)
        alerta_doc = next((a for a in alertas if a["agente"].id == docente.id), None)
        self.assertIsNotNone(alerta_doc)
        self.assertEqual(alerta_doc["faltas"], 9)
        self.assertEqual(alerta_doc["restantes"], 1)
        self.assertIn(alerta_doc["nivel"], ["ADVERTENCIA", "CRITICO"])

    def test_horario_designacion_franjas_multiples_y_calculo_fecha(self):
        """Verifica que una designación pueda tener múltiples franjas horarias y su cálculo por fecha exacta."""
        docente = Agente.objects.create(dni="35123456", legajo="LEG-351", apellido="Navarro", nombre="Sofía")
        
        # Designación con 2 franjas (Martes 2hs y Jueves 4hs = 6hs semanales)
        desig = Designacion.objects.create(
            agente=docente,
            materia=self.materia1,
            situacion_revista="TIT",
            activo=True
        )
        HorarioDesignacion.objects.create(
            designacion=desig,
            dia_semana="Martes",
            hora_inicio=time(18, 30),
            hora_fin=time(20, 0),
            horas_catedra=2,
            activo=True
        )
        HorarioDesignacion.objects.create(
            designacion=desig,
            dia_semana="Jueves",
            hora_inicio=time(18, 30),
            hora_fin=time(21, 30),
            horas_catedra=4,
            activo=True
        )

        # Total horas semanales
        self.assertEqual(desig.total_horas_semanales, 6)

        # 17/11/2026 fue Martes -> debe devolver 2 hs
        fecha_martes = date(2026, 11, 17)
        franjas_martes = HorarioService.obtener_franjas_docente_en_fecha(docente, fecha_martes)
        self.assertEqual(len(franjas_martes), 1)
        self.assertEqual(franjas_martes[0]["horas_catedra"], 2)
        self.assertEqual(HorarioService.calcular_horas_docente_en_fecha(docente, fecha_martes), 2)

        # 19/11/2026 es Jueves -> debe devolver 4 hs
        fecha_jueves = date(2026, 11, 19)
        franjas_jueves = HorarioService.obtener_franjas_docente_en_fecha(docente, fecha_jueves)
        self.assertEqual(len(franjas_jueves), 1)
        self.assertEqual(franjas_jueves[0]["horas_catedra"], 4)

        # 18/11/2026 fue Miércoles (sin cátedra) -> debe devolver 0 hs
        fecha_miercoles = date(2026, 11, 18)
        self.assertEqual(HorarioService.calcular_horas_docente_en_fecha(docente, fecha_miercoles), 0)

    def test_superposicion_horaria_validacion(self):
        """Verifica la detección de franjas horarias superpuestas y la admisión de clases consecutivas."""
        # 1. Superposición interna (mismo día con solape 18:30-20:30 y 19:30-21:30)
        franjas_solapadas = [
            {"dia_semana": "Lunes", "hora_inicio": time(18, 30), "hora_fin": time(20, 30), "horas_catedra": 2},
            {"dia_semana": "Lunes", "hora_inicio": time(19, 30), "hora_fin": time(21, 30), "horas_catedra": 2},
        ]
        valido_int, msg_int = HorarioService.validar_superposicion_franjas(franjas_solapadas)
        self.assertFalse(valido_int)
        self.assertIn("Superposición", msg_int)

        # 2. Clases consecutivas válidas (18:30 a 20:00 y 20:00 a 21:30)
        franjas_consecutivas = [
            {"dia_semana": "Lunes", "hora_inicio": time(18, 30), "hora_fin": time(20, 0), "horas_catedra": 2},
            {"dia_semana": "Lunes", "hora_inicio": time(20, 0), "hora_fin": time(21, 30), "horas_catedra": 2},
        ]
        valido_cons, _ = HorarioService.validar_superposicion_franjas(franjas_consecutivas)
        self.assertTrue(valido_cons)

        # 3. Superposición externa con otra cátedra del mismo docente
        docente = Agente.objects.create(dni="39999888", legajo="LEG-399", apellido="Ríos", nombre="Lucas")
        desig1 = Designacion.objects.create(agente=docente, materia=self.materia1, situacion_revista="TIT", activo=True)
        HorarioDesignacion.objects.create(designacion=desig1, dia_semana="Viernes", hora_inicio=time(18, 30), hora_fin=time(21, 30), horas_catedra=4, activo=True)

        nuevas_franjas_viernes = [
            {"dia_semana": "Viernes", "hora_inicio": time(19, 0), "hora_fin": time(22, 0), "horas_catedra": 4}
        ]
        valido_ext, msg_ext = HorarioService.validar_superposicion_franjas(nuevas_franjas_viernes, docente=docente)
        self.assertFalse(valido_ext)
        self.assertIn("Conflicto de horarios del docente", msg_ext)

    def test_suplencia_validaciones_dominio(self):
        """Verifica las reglas de negocio de Suplencia (anti auto-suplencia, coincidencia de materia, revista y baja histórica)."""
        titular = Agente.objects.create(dni="24111222", legajo="LEG-241", apellido="Valdez", nombre="Jorge")
        suplente = Agente.objects.create(dni="37333444", legajo="LEG-373", apellido="Romero", nombre="Mariana")

        desig_titular = Designacion.objects.create(agente=titular, materia=self.materia1, situacion_revista="TIT", activo=True)
        desig_suplente = Designacion.objects.create(agente=suplente, materia=self.materia1, situacion_revista="SUP", activo=True)

        # 1. Suplencia válida
        valido, msg = HorarioService.validar_suplencia(
            designacion_suplente=desig_suplente,
            designacion_cubierta=desig_titular,
            motivo="LICENCIA"
        )
        self.assertTrue(valido)

        suplencia = Suplencia.objects.create(
            designacion_suplente=desig_suplente,
            designacion_cubierta=desig_titular,
            motivo="LICENCIA",
            fecha_desde=date(2026, 10, 1),
            fecha_hasta=date(2026, 10, 31),
            activo=True
        )
        self.assertEqual(desig_suplente.suplencia_activa, suplencia)
        self.assertEqual(desig_titular.cobertura_activa, suplencia)

        # 2. Anti auto-suplencia (titular supliéndose a sí mismo)
        desig_auto = Designacion.objects.create(agente=titular, materia=self.materia1, situacion_revista="SUP", activo=True)
        valido_auto, msg_auto = HorarioService.validar_suplencia(
            designacion_suplente=desig_auto,
            designacion_cubierta=desig_titular
        )
        self.assertFalse(valido_auto)
        self.assertIn("auto-suplirse", msg_auto)

        # 3. Mismatch de materias
        desig_otra_mat = Designacion.objects.create(agente=suplente, materia=self.materia2, situacion_revista="SUP", activo=True)
        valido_mat, msg_mat = HorarioService.validar_suplencia(
            designacion_suplente=desig_otra_mat,
            designacion_cubierta=desig_titular
        )
        self.assertFalse(valido_mat)
        self.assertIn("no coincide", msg_mat)

        # 4. Desactivación histórica sin borrar al cambiar revista
        desig_suplente.situacion_revista = "TIT"
        desig_suplente.save()
        suplencia.refresh_from_db()
        self.assertFalse(suplencia.activo)  # Marcada inactiva/histórica
        self.assertEqual(Suplencia.objects.filter(designacion_suplente=desig_suplente).count(), 1)  # No se borró el registro
