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


class MensualExcelTests(SIGETBaseTestCase):
    def test_procesamiento_mensual_desagregacion_y_cuadros(self):
        """
        RN-04, RN-05, RN-07, RN-10, RN-11:
        Prueba el servicio de procesamiento mensual:
        - Desagregación por cátedra y día de la semana.
        - Rango continuo Desde / Hasta.
        - Asignación de Oficina 1452.
        - Separación estricta entre IL-01 e IL-02.
        - Asignación de Disposición oficial única numerada alfabéticamente.
        """
        # Crear docente titular con cátedra los miércoles (ej: 21 de Octubre de 2026 fue miércoles)
        titular = Agente.objects.create(dni="27888999", legajo="LEG-278", apellido="Álvarez", nombre="Martín", situacion_revista_defecto="TIT")
        suplente = Agente.objects.create(dni="33444555", legajo="LEG-334", apellido="Zalazar", nombre="Beatriz", situacion_revista_defecto="INT")

        # Cátedra de Martín los miércoles: Programación III con 4 horas
        Designacion.objects.create(
            agente=titular,
            materia=self.materia1,
            dia_semana="Miércoles",
            horas_catedra=4,
            activo=True
        )

        # Cátedra de Martín los jueves: Bases de Datos II con 5 horas
        Designacion.objects.create(
            agente=titular,
            materia=self.materia2,
            dia_semana="Jueves",
            horas_catedra=5,
            activo=True
        )

        # Registrar inasistencia justificada (Licencia Médica) del miércoles 21 al jueves 22 de Octubre de 2026
        dia_miercoles = date(2026, 10, 21)
        dia_jueves = date(2026, 10, 22)

        NovedadAsistencia.objects.create(
            agente=titular,
            fecha=dia_miercoles,
            estado="LIC",
            formulario_numero="F-101",
            tipo_licencia=self.lic_medica,
            suplente=suplente,
            registrado_por=self.user
        )
        NovedadAsistencia.objects.create(
            agente=titular,
            fecha=dia_jueves,
            estado="LIC",
            formulario_numero="F-101",
            tipo_licencia=self.lic_medica,
            suplente=suplente,
            registrado_por=self.user
        )

        # Ejecutar procesamiento mensual para Octubre 2026
        res = ProcesadorMensualService.procesar_mes(mes=10, anio=2026, usuario_responsable=self.user)
        self.assertTrue(res["success"])

        # Verificar renglones generados
        renglones_il02 = RenglonMensual.objects.filter(mes=10, anio=2026, cuadro="IL-02")
        self.assertEqual(renglones_il02.count(), 2)  # 1 fila para Miércoles (Prog III), 1 fila para Jueves (BD II)

        r_prog = renglones_il02.filter(materia_nombre=self.materia1.nombre).first()
        self.assertIsNotNone(r_prog)
        self.assertEqual(r_prog.horas_afectadas, 4)
        self.assertEqual(r_prog.desde, dia_miercoles)
        self.assertEqual(r_prog.hasta, dia_jueves)
        self.assertEqual(r_prog.oficina, 1452)
        self.assertEqual(r_prog.suplente, suplente)

        r_bd = renglones_il02.filter(materia_nombre=self.materia2.nombre).first()
        self.assertIsNotNone(r_bd)
        self.assertEqual(r_bd.horas_afectadas, 5)
        self.assertEqual(r_bd.desde, dia_miercoles)
        self.assertEqual(r_bd.hasta, dia_jueves)

        # Ambos renglones comparten la misma Disposición Oficial única para el docente y período
        self.assertIsNotNone(r_prog.disposicion)
        self.assertEqual(r_prog.disposicion, r_bd.disposicion)
        self.assertEqual(r_prog.disposicion.numero, 1)

    def test_exportador_excel_generacion(self):
        """Verifica que el servicio de exportación a Excel genere un archivo openpyxl válido con las pestañas requeridas."""
        buffer = ExportadorExcelService.generar_reporte_mensual(mes=10, anio=2026)
        self.assertIsInstance(buffer, BytesIO)
        self.assertGreater(buffer.getbuffer().nbytes, 1000)

        # Validar hojas del workbook
        wb = openpyxl.load_workbook(buffer)
        sheet_names = wb.sheetnames
        self.assertTrue(any("Resumen" in s for s in sheet_names))
        self.assertTrue(any("Cuadro IL-01" in s for s in sheet_names))
        self.assertTrue(any("Cuadro IL-02" in s for s in sheet_names))

    def test_asignacion_automatica_disposicion_mensual_rn11_rf16(self):
        """Verifica que el procesamiento mensual asigne disposiciones correlativas agrupadas alfabéticamente
        y que todas las materias/días del mismo formulario compartan la misma Disposición (RN-11, RF-16)."""
        docente_b = Agente.objects.create(dni="22111222", legajo="LEG-221", apellido="Barrios", nombre="Carlos")
        docente_z = Agente.objects.create(dni="22333444", legajo="LEG-223", apellido="Zárate", nombre="Ana")

        # Materias con horarios en viernes y lunes
        desig_b1 = Designacion.objects.create(agente=docente_b, materia=self.materia1, situacion_revista="TIT", activo=True)
        HorarioDesignacion.objects.create(designacion=desig_b1, dia_semana="Viernes", hora_inicio=time(18, 30), hora_fin=time(21, 30), horas_catedra=4, activo=True)
        HorarioDesignacion.objects.create(designacion=desig_b1, dia_semana="Lunes", hora_inicio=time(18, 30), hora_fin=time(21, 30), horas_catedra=4, activo=True)

        desig_z1 = Designacion.objects.create(agente=docente_z, materia=self.materia2, situacion_revista="TIT", activo=True)
        HorarioDesignacion.objects.create(designacion=desig_z1, dia_semana="Lunes", hora_inicio=time(18, 30), hora_fin=time(21, 30), horas_catedra=4, activo=True)

        # Licencia que cruza fin de semana (Viernes 06/11/2026 y Lunes 09/11/2026) con el mismo formulario
        NovedadAsistencia.objects.create(
            agente=docente_b, fecha=date(2026, 11, 6), estado="LIC",
            formulario_numero="F-777/2026", tipo_licencia=self.lic_medica
        )
        NovedadAsistencia.objects.create(
            agente=docente_b, fecha=date(2026, 11, 9), estado="LIC",
            formulario_numero="F-777/2026", tipo_licencia=self.lic_medica
        )

        # Inasistencia para Zárate (Lunes 09/11/2026)
        NovedadAsistencia.objects.create(
            agente=docente_z, fecha=date(2026, 11, 9), estado="I"
        )

        # Procesar mes
        res = ProcesadorMensualService.procesar_mes(mes=11, anio=2026, usuario_responsable=self.user)
        self.assertTrue(res["success"])

        # Verificar renglones de Barrios: viernes y lunes deben compartir la misma disposición (RN-11)
        renglones_b = RenglonMensual.objects.filter(agente=docente_b, mes=11, anio=2026)
        self.assertEqual(renglones_b.count(), 2)
        disp_ids = {r.disposicion_id for r in renglones_b}
        self.assertEqual(len(disp_ids), 1)  # Exactamente 1 disposición compartida

        # Barrios (B) debe tener número menor que Zárate (Z) por orden alfabético de apellido (RF-16)
        disp_b = renglones_b.first().disposicion
        renglones_z = RenglonMensual.objects.filter(agente=docente_z, mes=11, anio=2026)
        disp_z = renglones_z.first().disposicion
        self.assertLess(disp_b.numero, disp_z.numero)

        # Re-procesar mes: no debe dejar disposiciones huérfanas ni inflar números
        ProcesadorMensualService.procesar_mes(mes=11, anio=2026, usuario_responsable=self.user)
        self.assertEqual(Disposicion.objects.filter(anio=2026, renglones__isnull=True).count(), 0)
