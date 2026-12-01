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


class DesignacionesTests(SIGETBaseTestCase):
    def test_vistas_designaciones_list_y_detail(self):
        """Verifica que las vistas de listado y detalle de designación respondan exitosamente."""
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(dni="31555444", legajo="LEG-315", apellido="Acosta", nombre="Silvia")
        desig = Designacion.objects.create(agente=docente, materia=self.materia1, situacion_revista="TIT", activo=True)
        HorarioDesignacion.objects.create(designacion=desig, dia_semana="Lunes", hora_inicio=time(18, 30), hora_fin=time(21, 30), horas_catedra=4, activo=True)

        # Listado
        res_list = self.client.get("/designaciones/")
        self.assertEqual(res_list.status_code, 200)
        self.assertContains(res_list, "Acosta")

        # Detalle
        res_det = self.client.get(f"/designaciones/{desig.pk}/")
        self.assertEqual(res_det.status_code, 200)
        self.assertContains(res_det, "Ficha Oficial de Designación")
        self.assertContains(res_det, "Franjas Horarias Semanales")

    def test_asignar_suplencia_vista_formulario_y_reglas_negocio(self):
        """Verifica la pantalla y flujo completo de Asignar Suplencia:
        - Renderizado del formulario y metadata reactiva.
        - Bloqueo de auto-suplencia institucional.
        - Creación de Designación en revista 'SUP' con herencia de materia, carrera y horarios (1:N).
        - Vinculación de Suplencia y registro en Auditoría (RF-20).
        - Reflejo en la tabla de Cátedras y Horarios.
        """
        self.client.login(username="testadmin", password="password123")
        titular = Agente.objects.create(dni="27111222", legajo="LEG-271", apellido="Gómez", nombre="Carlos")
        suplente = Agente.objects.create(dni="34333444", legajo="LEG-343", apellido="Fernández", nombre="Laura")

        desig_titular = Designacion.objects.create(
            agente=titular,
            materia=self.materia1,
            situacion_revista="TIT",
            activo=True
        )
        HorarioDesignacion.objects.create(
            designacion=desig_titular,
            dia_semana="Lunes",
            hora_inicio=time(18, 30),
            hora_fin=time(21, 30),
            horas_catedra=4,
            activo=True
        )

        # 1. GET /designaciones/suplencia/nueva/
        resp_get = self.client.get("/designaciones/suplencia/nueva/")
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, "Designar Suplencia Institucional")
        self.assertContains(resp_get, "Docente Suplente")
        self.assertContains(resp_get, "Cátedra y Docente Titular o Interino a Suplantar")

        # 2. Intento de Auto-Suplencia (titular intenta suplirse a sí mismo)
        resp_auto = self.client.post("/designaciones/suplencia/nueva/", data={
            "docente_suplente": titular.id,
            "designacion_cubierta": desig_titular.id,
            "motivo": "LICENCIA",
            "fecha_desde": "2026-11-20",
            "sin_termino": "on"
        })
        self.assertEqual(resp_auto.status_code, 200)
        self.assertIn("docente_suplente", resp_auto.context["form"].errors)
        self.assertIn("no puede auto-suplirse", resp_auto.context["form"].errors["docente_suplente"][0])
        self.assertContains(resp_auto, "no puede auto-suplirse")

        # 3. Asignación válida de Suplencia
        resp_post = self.client.post("/designaciones/suplencia/nueva/", data={
            "docente_suplente": suplente.id,
            "designacion_cubierta": desig_titular.id,
            "motivo": "LICENCIA",
            "fecha_desde": "2026-11-20",
            "sin_termino": "on",
            "instrumento_legal": "Disp. N° 099/26",
            "observaciones": "Cobertura por licencia médica del titular"
        })
        self.assertRedirects(resp_post, "/designaciones/")

        # 4. Verificar creación de la Designación Suplente (revista SUP y herencia de horarios)
        desig_sup = Designacion.objects.filter(agente=suplente, materia=self.materia1).first()
        self.assertIsNotNone(desig_sup)
        self.assertEqual(desig_sup.situacion_revista, "SUP")
        self.assertEqual(desig_sup.total_horas_semanales, 4)

        # Franja horaria replicada
        franjas_sup = desig_sup.horarios.filter(activo=True)
        self.assertEqual(franjas_sup.count(), 1)
        self.assertEqual(franjas_sup[0].dia_semana, "Lunes")
        self.assertEqual(franjas_sup[0].horas_catedra, 4)

        # 5. Verificar creación del registro Suplencia
        suplencia = Suplencia.objects.filter(designacion_suplente=desig_sup).first()
        self.assertIsNotNone(suplencia)
        self.assertEqual(suplencia.designacion_cubierta, desig_titular)
        self.assertEqual(suplencia.motivo, "LICENCIA")
        self.assertEqual(suplencia.instrumento_legal, "Disp. N° 099/26")
        self.assertTrue(suplencia.activo)

        # 6. Verificar Auditoría inmutable (RF-20)
        audit = Auditoria.objects.filter(accion="ASIGNAR_SUPLENCIA").first()
        self.assertIsNotNone(audit)
        self.assertIn("Laura", audit.detalles)
        self.assertIn("Carlos", audit.detalles)
        self.assertIn("Disp. N° 099/26", audit.detalles)

        # 7. Verificar reflejo en la tabla de Cátedras y Horarios
        res_list = self.client.get("/designaciones/")
        self.assertEqual(res_list.status_code, 200)
        self.assertContains(res_list, "Suple a:")
        self.assertContains(res_list, "Gómez, Carlos")

    def test_edicion_designacion_baja_logica_conserva_horarios_sin_error_fila_extra(self):
        """
        Verifica que al editar una designación existente para desactivarla (baja lógica activo=False):
        1. En GET, el formset no renderiza filas extras vacías (extra=0 cuando ya tiene horarios).
        2. Al enviar el POST desactivando la designación y manteniendo las franjas horarias existentes:
           - No falle por validación de fila extra vacía (empty_permitted=True / has_changed).
           - Se guarde correctamente en la base de datos con activo=False.
           - Conserve sus franjas horarias intactas.
           - Registre la auditoría (MODIFICACION_DESIGNACION).
           - Emita mensaje de éxito y redirija a /designaciones/.
        """
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(
            dni="29999000",
            legajo="LEG-299",
            apellido="Suárez",
            nombre="Claudio",
            activo=True
        )
        desig = Designacion.objects.create(
            agente=docente,
            materia=self.materia1,
            cargo_codigo="Cátedra",
            situacion_revista="TIT",
            activo=True
        )
        h1 = HorarioDesignacion.objects.create(
            designacion=desig,
            dia_semana="Martes",
            hora_inicio=time(18, 30),
            hora_fin=time(20, 0),
            horas_catedra=2,
            activo=True
        )
        h2 = HorarioDesignacion.objects.create(
            designacion=desig,
            dia_semana="Jueves",
            hora_inicio=time(18, 30),
            hora_fin=time(21, 30),
            horas_catedra=4,
            activo=True
        )

        # 1. GET: Debe renderizar exactamente las 2 franjas existentes sin fila extra vacía
        resp_get = self.client.get(f"/designaciones/{desig.pk}/editar/")
        self.assertEqual(resp_get.status_code, 200)
        formset_get = resp_get.context["horario_formset"]
        self.assertEqual(len(formset_get.forms), 2)

        # 2. POST: Desactivar designación (sin switch 'activo') enviando las 2 franjas existentes
        # más un formulario extra vacío para verificar que no sea obligatorio ni impida guardar
        post_data = {
            "agente": docente.pk,
            "materia": self.materia1.pk,
            "cargo_codigo": "Cátedra",
            "situacion_revista": "TIT",
            "instrumento_legal": "Res. 101/26",
            "vigencia_desde": "SIN INICIO",
            "vigencia_hasta": "SIN TERMINO",
            # 'activo' omitido para pasar de activa a inactiva
            "observaciones": "Baja lógica por adecuación de planta",
            "horarios-TOTAL_FORMS": "3",
            "horarios-INITIAL_FORMS": "2",
            "horarios-MIN_NUM_FORMS": "0",
            "horarios-MAX_NUM_FORMS": "1000",
            "horarios-0-id": h1.id,
            "horarios-0-dia_semana": h1.dia_semana,
            "horarios-0-hora_inicio": "18:30",
            "horarios-0-hora_fin": "20:00",
            "horarios-0-horas_catedra": "2",
            "horarios-0-activo": "on",
            "horarios-1-id": h2.id,
            "horarios-1-dia_semana": h2.dia_semana,
            "horarios-1-hora_inicio": "18:30",
            "horarios-1-hora_fin": "21:30",
            "horarios-1-horas_catedra": "4",
            "horarios-1-activo": "on",
            # Fila extra vacía (no debe bloquear con 'Este campo es obligatorio')
            "horarios-2-id": "",
            "horarios-2-dia_semana": "",
            "horarios-2-hora_inicio": "",
            "horarios-2-hora_fin": "",
            "horarios-2-horas_catedra": "",
            "horarios-2-activo": "on",
        }
        resp_post = self.client.post(f"/designaciones/{desig.pk}/editar/", data=post_data, follow=True)
        self.assertRedirects(resp_post, "/designaciones/")

        # 3. Validar estado en base de datos
        desig.refresh_from_db()
        self.assertFalse(desig.activo)
        self.assertEqual(desig.horarios.count(), 2)
        dias_horarios = list(desig.horarios.values_list("dia_semana", flat=True))
        self.assertIn("Martes", dias_horarios)
        self.assertIn("Jueves", dias_horarios)

        # 4. Validar mensaje de éxito
        self.assertContains(resp_post, "actualizada con éxito")

        # 5. Validar auditoría registrada
        audit = Auditoria.objects.filter(
            accion="MODIFICACION_DESIGNACION",
            detalles__contains=f"Designación ID {desig.id}"
        ).first()
        self.assertIsNotNone(audit)

    def test_asociacion_designacion_carrera_plan_estudio_rf03_rf05_rn02(self):
        """Verifica la asociación directa de designaciones a su Carrera, Plan de estudio y Situación de revista (RF-03, RF-05, RN-02)."""
        self.carrera.resolucion = "Res. 1045/18 MECCyT"
        self.carrera.save()
        docente = Agente.objects.create(dni="25999111", legajo="LEG-259", apellido="Sosa", nombre="Mariana")
        desig = Designacion.objects.create(
            agente=docente,
            materia=self.materia1,
            situacion_revista="INT",
            activo=True
        )
        self.assertEqual(desig.carrera, self.carrera)
        self.assertEqual(desig.plan_estudio, "Res. 1045/18 MECCyT")
        self.assertEqual(desig.situacion_revista, "INT")

        # Verificar formulario DesignacionForm
        from gestion.forms import DesignacionForm
        form = DesignacionForm()
        label = form.fields["materia"].label_from_instance(self.materia1)
        self.assertIn(self.materia1.nombre, label)
        self.assertIn(self.carrera.codigo, label)
        self.assertIn("Res. 1045/18 MECCyT", label)

    def test_designacion_baja_logica_rf04_rn03(self):
        """Verifica que la baja de designaciones sea estrictamente lógica, preservando el registro y sus planillas históricas (RF-04, RN-03)."""
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(dni="27444333", legajo="LEG-274", apellido="Flores", nombre="Gonzalo")
        desig = Designacion.objects.create(
            agente=docente,
            materia=self.materia1,
            situacion_revista="TIT",
            activo=True
        )
        HorarioDesignacion.objects.create(
            designacion=desig,
            dia_semana="Miércoles",
            hora_inicio=time(18, 30),
            hora_fin=time(21, 30),
            horas_catedra=4,
            activo=True
        )

        # Asociar un renglón mensual histórico que no debe eliminarse jamás
        renglon = RenglonMensual.objects.create(
            mes=10,
            anio=2026,
            cuadro="IL-01",
            agente=docente,
            designacion=desig,
            materia_nombre=desig.materia.nombre,
            carrera_nombre=desig.materia.carrera.nombre,
            situacion_revista=desig.situacion_revista,
            horas_afectadas=4,
            desde=date(2026, 10, 5),
            hasta=date(2026, 10, 5),
            tipo_licencia=self.lic_medica,
            articulo=self.lic_medica.articulo,
            codigo_licencia=self.lic_medica.codigo
        )

        # 1. Ejecutar baja lógica desde la vista /designaciones/<pk>/baja/
        resp = self.client.post(f"/designaciones/{desig.pk}/baja/", follow=True)
        self.assertEqual(resp.status_code, 200)

        # 2. La designación DEBE seguir existiendo en la base de datos (RN-03: no borrado físico)
        self.assertTrue(Designacion.objects.filter(pk=desig.pk).exists())
        desig.refresh_from_db()
        self.assertFalse(desig.activo)
        self.assertNotEqual(desig.vigencia_hasta, "SIN TERMINO")

        # 3. Los horarios deben pasar a inactivos
        self.assertEqual(desig.horarios.filter(activo=True).count(), 0)

        # 4. El renglón mensual histórico de la planilla NO debe haberse borrado
        self.assertTrue(RenglonMensual.objects.filter(pk=renglon.pk).exists())

        # 5. Auditoría registrada
        audit = Auditoria.objects.filter(
            accion="BAJA_LOGICA_DESIGNACION",
            detalles__contains=f"Designación ID {desig.id}"
        ).first()
        self.assertIsNotNone(audit)

        # 6. Método desig.delete() directo también ejecuta baja lógica sin borrar fila
        desig.activo = True
        desig.save()
        desig.delete()
        self.assertTrue(Designacion.objects.filter(pk=desig.pk).exists())
        desig.refresh_from_db()
        self.assertFalse(desig.activo)
