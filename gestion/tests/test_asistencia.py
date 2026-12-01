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


class AsistenciaTests(SIGETBaseTestCase):
    def test_cambio_estado_combo_box_y_dias(self):
        """Verifica la actualización de estado vía combo box y la propagación de días de suplencia/licencia."""
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(dni="18555666", legajo="LEG-185", apellido="Medina", nombre="Hugo")

        # 1. Enviar cambio de estado a Inasistencia (I) sin especificar 'dias' (default 1 jornada) vía AJAX
        resp_directo = self.client.post(
            "/asistencia/?fecha=2026-11-09",
            data={
                "agente_id": docente.id,
                "estado": "I",
                "ajax": "1"
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(resp_directo.status_code, 200)
        json_directo = resp_directo.json()
        self.assertEqual(json_directo["status"], "ok")
        self.assertEqual(json_directo["estado"], "I")
        self.assertEqual(json_directo["dias"], 1)

        # 2. Enviar cambio de estado a Licencia Médica (LIC) por 3 días vía AJAX
        response = self.client.post(
            "/asistencia/?fecha=2026-11-10",
            data={
                "agente_id": docente.id,
                "estado": "LIC",
                "dias": 3,
                "ajax": "1"
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )
        self.assertEqual(response.status_code, 200)
        json_data = response.json()
        self.assertEqual(json_data["status"], "ok")
        self.assertEqual(json_data["estado"], "LIC")
        self.assertEqual(json_data["dias"], 3)
        self.assertIn("resumen", json_data)

        # 3. Verificar que se crearon los 3 días continuos en NovedadAsistencia
        novs = NovedadAsistencia.objects.filter(agente=docente, fecha__gte=date(2026, 11, 10)).order_by("fecha")
        self.assertEqual(novs.count(), 3)
        self.assertEqual(novs[0].fecha, date(2026, 11, 10))
        self.assertEqual(novs[1].fecha, date(2026, 11, 11))
        self.assertEqual(novs[2].fecha, date(2026, 11, 12))
        for n in novs:
            self.assertEqual(n.estado, "LIC")

        # 4. Verificar registros en Auditoría (el modelo ordena por -timestamp: first() es el más reciente)
        auditoria_lic = Auditoria.objects.filter(accion="CAMBIO_ESTADO_ASISTENCIA").first()
        self.assertIsNotNone(auditoria_lic)
        self.assertIn("Hugo", auditoria_lic.detalles)
        self.assertIn("LIC", auditoria_lic.detalles)

        auditoria_i = Auditoria.objects.filter(accion="CAMBIO_ESTADO_ASISTENCIA").last()
        self.assertIsNotNone(auditoria_i)
        self.assertIn("Hugo", auditoria_i.detalles)
        self.assertIn("Estado: I", auditoria_i.detalles)

        # 5. Verificar que la pantalla GET renderiza la columna 'Formulario / Cobertura' y no tiene inputs editables de días
        resp_get = self.client.get("/asistencia/?fecha=2026-11-10")
        self.assertEqual(resp_get.status_code, 200)
        contenido = resp_get.content.decode("utf-8")
        self.assertIn("Formulario / Cobertura", contenido)
        self.assertNotIn("input_dias_", contenido)
        self.assertNotIn("modificarDias", contenido)

    def test_edicion_justificacion_rango_acortado_desvincula_y_actualiza_grilla(self):
        """
        Verifica que al acortar el rango de una justificación/formulario (ej. de 10d a 5d):
        1. Los 5 días vigentes conserven el formulario, estado y tipo de licencia.
        2. Los 5 días fuera del rango queden desvinculados del formulario y restaurados a Inasistencia (I).
        3. La grilla diaria muestre 5d (no 10d) y el nuevo rango vigente.
        4. Se registre la acción en Auditoría.
        5. Los días desvinculados puedan editarse manualmente en la grilla diaria.
        """
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(
            dni="32888999",
            legajo="LEG-328",
            apellido="Valenzuela",
            nombre="Marcos",
            activo=True
        )
        self._dar_catedra_toda_la_semana(docente)

        # 1. Registrar justificación inicial de 10 días (10/11/2026 al 19/11/2026)
        f_desde_orig = date(2026, 11, 10)
        f_hasta_orig = date(2026, 11, 19)
        form_num = "F-1042/26"

        res_inicial = JustificacionService.aplicar_justificacion(
            agente=docente,
            fecha_desde=f_desde_orig,
            fecha_hasta=f_hasta_orig,
            formulario_numero=form_num,
            estado="LIC",
            tipo_licencia=self.lic_medica,
            usuario=self.user,
            observaciones="Reposo por faringitis"
        )
        self.assertEqual(res_inicial["dias_procesados"], 10)
        self.assertEqual(res_inicial["dias_desvinculados"], 0)

        # Verificar que existen 10 registros asociados al formulario
        self.assertEqual(
            NovedadAsistencia.objects.filter(agente=docente, formulario_numero=form_num).count(),
            10
        )

        # Verificar que la grilla del 10/11/2026 refleja 10 días
        res_grid_10d = self.client.get(f"/asistencia/?fecha={f_desde_orig.strftime('%Y-%m-%d')}")
        self.assertEqual(res_grid_10d.status_code, 200)
        fila_doc = next(f for f in res_grid_10d.context["filas"] if f["agente"].id == docente.id)
        self.assertEqual(fila_doc["dias_periodo"], 10)
        self.assertContains(res_grid_10d, "10d")

        # 2. Simular edición en modal: acortar período de 10d a 5d (10/11/2026 al 14/11/2026)
        f_hasta_nueva = date(2026, 11, 14)
        resp_post = self.client.post(f"/asistencia/?fecha={f_desde_orig.strftime('%Y-%m-%d')}", data={
            "accion": "justificar_modal",
            "agente_id": docente.id,
            "formulario_numero": form_num,
            "formulario_original": form_num,
            "fecha": f_desde_orig.strftime("%Y-%m-%d"),
            "fecha_desde": f_desde_orig.strftime("%Y-%m-%d"),
            "fecha_hasta": f_hasta_nueva.strftime("%Y-%m-%d"),
            "fecha_desde_original": f_desde_orig.strftime("%Y-%m-%d"),
            "fecha_hasta_original": f_hasta_orig.strftime("%Y-%m-%d"),
            "estado": "LIC",
            "tipo_licencia_id": self.lic_medica.id,
            "observaciones": "Reposo acortado con alta médica anticipada"
        })
        self.assertRedirects(resp_post, f"/asistencia/?fecha={f_desde_orig.strftime('%Y-%m-%d')}")

        # 3. Comprobar registros vigentes en base de datos: solo 5 días conservan el formulario
        qs_form_5d = NovedadAsistencia.objects.filter(agente=docente, formulario_numero=form_num)
        self.assertEqual(qs_form_5d.count(), 5)
        for nov in qs_form_5d:
            self.assertEqual(nov.estado, "LIC")
            self.assertEqual(nov.tipo_licencia, self.lic_medica)
            self.assertGreaterEqual(nov.fecha, f_desde_orig)
            self.assertLessEqual(nov.fecha, f_hasta_nueva)

        # 4. Comprobar días que salieron del rango (15/11/2026 al 19/11/2026): desvinculados y con estado 'I'
        qs_desvinculados = NovedadAsistencia.objects.filter(
            agente=docente,
            fecha__range=(date(2026, 11, 15), date(2026, 11, 19))
        )
        self.assertEqual(qs_desvinculados.count(), 5)
        for nov_desv in qs_desvinculados:
            self.assertIsNone(nov_desv.formulario_numero)
            self.assertIsNone(nov_desv.tipo_licencia)
            self.assertIsNone(nov_desv.suplente)
            self.assertEqual(nov_desv.estado, "I")

        # 5. Comprobar que en la grilla diaria se refleja coherentemente '5d' (y ya no '10d')
        res_grid_5d = self.client.get(f"/asistencia/?fecha={f_desde_orig.strftime('%Y-%m-%d')}")
        self.assertEqual(res_grid_5d.status_code, 200)
        fila_editada = next(f for f in res_grid_5d.context["filas"] if f["agente"].id == docente.id)
        self.assertEqual(fila_editada["dias_periodo"], 5)
        self.assertContains(res_grid_5d, "5d")
        self.assertNotContains(res_grid_5d, "10d")

        # 6. Comprobar que en la fecha 16/11/2026 (día desvinculado) aparece con 'Pendiente F.'
        res_grid_dia_fuera = self.client.get("/asistencia/?fecha=2026-11-16")
        self.assertEqual(res_grid_dia_fuera.status_code, 200)
        fila_fuera = next(f for f in res_grid_dia_fuera.context["filas"] if f["agente"].id == docente.id)
        self.assertEqual(fila_fuera["estado"], "I")
        self.assertIsNone(fila_fuera["novedad"].formulario_numero)

        # 7. Comprobar Auditoría
        audit_mod = Auditoria.objects.filter(accion="MODIFICACION_JUSTIFICACION").first()
        self.assertIsNotNone(audit_mod)
        self.assertIn("F-1042/26", audit_mod.detalles)
        self.assertIn("Valenzuela, Marcos", audit_mod.detalles)
        self.assertIn("Días desvinculados fuera de rango restaurados a Inasistencia (I): 5", audit_mod.detalles)

    def test_asistencia_diaria_flujo_rf07_rf08_rf09_rf11_rf18(self):
        """Verifica la carga ágil por planilla, transición I -> LIC, alerta preventiva y limpieza al volver a PR (RF-07, RF-08, RF-09, RF-11, RF-18)."""
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(dni="29111333", legajo="LEG-291", apellido="Méndez", nombre="Lucas")
        self._dar_catedra_toda_la_semana(docente)
        fecha_test = date(2026, 11, 10)

        # 1. Carga inicial: Inasistencia (I) (RF-07, RF-08)
        resp = self.client.post("/asistencia/", data={
            "agente_id": docente.pk,
            "estado": "I",
            "dias": "1",
            "fecha": fecha_test.strftime("%Y-%m-%d")
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.status_code, 200)

        nov = NovedadAsistencia.objects.get(agente=docente, fecha=fecha_test)
        self.assertEqual(nov.estado, "I")
        self.assertIsNone(nov.formulario_numero)

        # 2. Transición a LIC con formulario físico (RF-09, RF-11)
        res_justif = JustificacionService.aplicar_justificacion(
            agente=docente,
            fecha_desde=fecha_test,
            fecha_hasta=fecha_test,
            formulario_numero="F-888/2026",
            estado="LIC",
            tipo_licencia=self.lic_medica,
            usuario=self.user
        )
        self.assertTrue(res_justif["success"])
        nov.refresh_from_db()
        self.assertEqual(nov.estado, "LIC")
        self.assertEqual(nov.formulario_numero, "F-888/2026")

        # 3. Consultar planilla diaria: verificar advertencia preventiva disponible (RF-18)
        resp_get = self.client.get(f"/asistencia/?fecha={fecha_test.strftime('%Y-%m-%d')}")
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, "Licencia Activa")

        # 4. Cambio 19: con licencia presentada NO se puede marcar Presente (el servidor lo rechaza)
        resp_pr = self.client.post("/asistencia/", data={
            "agente_id": docente.pk,
            "estado": "PR",
            "dias": "1",
            "fecha": fecha_test.strftime("%Y-%m-%d")
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp_pr.status_code, 400)
        nov.refresh_from_db()
        self.assertEqual(nov.estado, "LIC")
        self.assertEqual(nov.formulario_numero, "F-888/2026")

        # 5. Sin formulario (carga rápida) sí puede volver a Presente y se limpia todo
        nov.formulario_numero = None
        nov.save()
        resp_pr = self.client.post("/asistencia/", data={
            "agente_id": docente.pk,
            "estado": "PR",
            "dias": "1",
            "fecha": fecha_test.strftime("%Y-%m-%d")
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp_pr.status_code, 200)
        nov.refresh_from_db()
        self.assertEqual(nov.estado, "PR")
        self.assertIsNone(nov.formulario_numero)
        self.assertIsNone(nov.tipo_licencia)
        self.assertIsNone(nov.suplente)
