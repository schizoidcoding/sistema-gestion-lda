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


class AgentesCsvLoginTests(SIGETBaseTestCase):
    def test_agente_detail_selector_periodo_resumen_anual_y_referencia_temporal(self):
        """Verifica la consulta y presentación mensual en la Ficha del Docente (RF-14, RF-17, RF-18):
        - Filtro mensual sin alteración de datos de otros meses.
        - Preservación de bloques que cruzan meses (Nov a Dic) vinculados al mismo formulario.
        - Resumen anual independiente del filtro de mes.
        - Referencias temporales y estados RF-08.
        """
        self.client.login(username="testadmin", password="password123")
        docente = Agente.objects.create(dni="28444555", legajo="LEG-284", apellido="Benítez", nombre="Clara")
        suplente = Agente.objects.create(dni="33888999", legajo="LEG-338", apellido="Paredes", nombre="Ramiro")
        tipo_lic = self.lic_medica

        # 1. Crear inasistencias en Octubre 2026
        NovedadAsistencia.objects.create(agente=docente, fecha=date(2026, 10, 5), estado="I")
        NovedadAsistencia.objects.create(agente=docente, fecha=date(2026, 10, 6), estado="I")

        # 2. Crear bloque justificado continuo que cruza de Noviembre a Diciembre (28/11/2026 a 02/12/2026 = 5 días) (RF-14)
        fechas_bloque = [
            date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30),
            date(2026, 12, 1), date(2026, 12, 2)
        ]
        for f in fechas_bloque:
            NovedadAsistencia.objects.create(
                agente=docente,
                fecha=f,
                estado="LIC",
                formulario_numero="F-9900/26",
                tipo_licencia=tipo_lic,
                suplente=suplente,
                observaciones="Reposo domiciliario"
            )

        total_esperado = 2 + 5
        self.assertEqual(NovedadAsistencia.objects.filter(agente=docente).count(), total_esperado)

        # 3. Consulta de NOVIEMBRE 2026 (?mes=11&anio=2026)
        res_nov = self.client.get(f"/agentes/{docente.pk}/?mes=11&anio=2026")
        self.assertEqual(res_nov.status_code, 200)

        # Debe mostrar únicamente los 3 días de noviembre en la tabla del período
        novedades_mes_nov = res_nov.context["novedades_mes"]
        self.assertEqual(novedades_mes_nov.count(), 3)
        self.assertEqual(novedades_mes_nov[0].fecha, date(2026, 11, 28))
        self.assertEqual(novedades_mes_nov[2].fecha, date(2026, 11, 30))

        # El resumen anual (RF-18) debe reflejar todo el año 2026 (2 faltas en octubre + 5 licencias totales)
        resumen_anual_nov = res_nov.context["resumen_anual"]
        self.assertEqual(resumen_anual_nov["faltas"], 2)
        self.assertEqual(resumen_anual_nov["licencias"], 5)
        self.assertEqual(resumen_anual_nov["restantes_faltas"], 8)
        self.assertEqual(resumen_anual_nov["cuadro_il02_count"], 5)

        # En la plantilla de noviembre se visualiza el formulario y suplente
        self.assertContains(res_nov, "F-9900/26")
        self.assertContains(res_nov, "Paredes")
        self.assertContains(res_nov, "Noviembre")

        # 4. Consulta de DICIEMBRE 2026 (?mes=12&anio=2026)
        res_dic = self.client.get(f"/agentes/{docente.pk}/?mes=12&anio=2026")
        self.assertEqual(res_dic.status_code, 200)

        # Debe mostrar únicamente los 2 días de diciembre en la tabla del período
        novedades_mes_dic = res_dic.context["novedades_mes"]
        self.assertEqual(novedades_mes_dic.count(), 2)
        self.assertEqual(novedades_mes_dic[0].fecha, date(2026, 12, 1))
        self.assertEqual(novedades_mes_dic[1].fecha, date(2026, 12, 2))

        # El resumen anual (RF-18) permanece IDÉNTICO e INDEPENDIENTE del cambio de mes
        resumen_anual_dic = res_dic.context["resumen_anual"]
        self.assertEqual(resumen_anual_dic["faltas"], 2)
        self.assertEqual(resumen_anual_dic["licencias"], 5)
        self.assertEqual(resumen_anual_dic["restantes_faltas"], 8)
        self.assertEqual(resumen_anual_dic["cuadro_il02_count"], 5)

        # En la plantilla de diciembre también se conserva el vínculo con el formulario y suplente
        self.assertContains(res_dic, "F-9900/26")
        self.assertContains(res_dic, "Paredes")
        self.assertContains(res_dic, "Diciembre")

        # 5. Comprobar que ningún registro fue modificado ni eliminado
        self.assertEqual(NovedadAsistencia.objects.filter(agente=docente).count(), total_esperado)

        # 6. Comprobar referencias temporales en el HTML
        self.assertContains(res_nov, "Ref. temporal")
        self.assertContains(res_nov, "Futura")

        # Octubre contiene fechas transcurridas
        res_oct = self.client.get(f"/agentes/{docente.pk}/?mes=10&anio=2026")
        self.assertEqual(res_oct.status_code, 200)
        self.assertContains(res_oct, "Transcurrida")
        self.assertEqual(res_oct.context["novedades_mes"].count(), 2)

    def test_importar_csv_valido_preserva_ceros_y_crea_agentes(self):
        """Valida que un CSV bien formateado cree docentes, preserve ceros a la izquierda (RN-01) y registre auditoría."""
        self.client.login(username="testadmin", password="password123")
        csv_content = (
            "dni,apellido,nombre,legajo,condicion_revista,email,telefono\n"
            "04812345,Gómez,Laura,LEG-048,TITULAR,laura@ies.edu.ar,3624123456\n"
            "28999888,Pérez,Carlos,LEG-289,INTERINO,carlos@ies.edu.ar,3624999888\n"
        ).encode("utf-8")

        archivo = SimpleUploadedFile("docentes_validos.csv", csv_content, content_type="text/csv")
        resp = self.client.post("/importar-csv/", data={"archivo_csv": archivo})

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Importación completada")

        # Verificar RN-01: preservación estricta de ceros a la izquierda en DNI
        agente_cero = Agente.objects.filter(dni="04812345").first()
        self.assertIsNotNone(agente_cero)
        self.assertEqual(agente_cero.dni, "04812345")
        self.assertEqual(agente_cero.apellido, "Gómez")
        # Cambio 21: la condición de revista del CSV se ignora
        self.assertEqual(agente_cero.situacion_revista_defecto, "TIT")  # valor por defecto del modelo

        agente_dos = Agente.objects.filter(dni="28999888").first()
        self.assertIsNotNone(agente_dos)
        self.assertEqual(agente_dos.situacion_revista_defecto, "TIT")  # "INTERINO" del CSV no se toma

        # Verificar Auditoría
        audit = Auditoria.objects.filter(accion="IMPORTACION_CSV_AGENTES").first()
        self.assertIsNotNone(audit)
        self.assertIn("Se importaron 2 agentes nuevos", audit.detalles)

    def test_importar_csv_rechaza_extensiones_invalidas(self):
        """Valida que archivos ejecutables o documentos no aptos (.exe, .pdf, .docx, .pptx) sean rechazados limpiamente sin error 500."""
        self.client.login(username="testadmin", password="password123")

        archivos_invalidos = [
            ("malicioso.exe", b"MZ\x90\x00BinaryExeContent", "application/x-msdownload"),
            ("documento.pdf", b"%PDF-1.4 Fake PDF Content", "application/pdf"),
            ("informe.docx", b"PK\x03\x04WordDocumentFakeContent", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("presentacion.pptx", b"PK\x03\x04PowerPointFakeContent", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
        ]

        total_agentes_antes = Agente.objects.count()

        for nombre_archivo, bytes_contenido, mime in archivos_invalidos:
            archivo = SimpleUploadedFile(nombre_archivo, bytes_contenido, content_type=mime)
            resp = self.client.post("/importar-csv/", data={"archivo_csv": archivo})

            # Nunca debe arrojar error 500 ni romperse
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "no permitida")
            # Ningún agente debe ser creado
            self.assertEqual(Agente.objects.count(), total_agentes_antes)

    def test_importar_csv_rechaza_contenido_binario_en_archivo_csv(self):
        """Valida que un archivo con extensión .csv pero contenido binario (bytes nulos) sea rechazado sin error 500."""
        self.client.login(username="testadmin", password="password123")
        archivo_binario = SimpleUploadedFile(
            "trampa.csv",
            b"dni,apellido,nombre\n\x00\x01\x02\x03\x04",
            content_type="text/csv"
        )

        total_agentes_antes = Agente.objects.count()
        resp = self.client.post("/importar-csv/", data={"archivo_csv": archivo_binario})

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "binario")
        self.assertEqual(Agente.objects.count(), total_agentes_antes)

    def test_importar_csv_rechaza_archivo_sin_columna_dni(self):
        """Valida que un CSV sin columna obligatoria de DNI/documento sea rechazado con mensaje descriptivo sin error 500."""
        self.client.login(username="testadmin", password="password123")
        csv_invalido = (
            "nombre,apellido,email,telefono\n"
            "Juan,Perez,juan@mail.com,123456\n"
        ).encode("utf-8")

        archivo = SimpleUploadedFile("sin_dni.csv", csv_invalido, content_type="text/csv")
        total_agentes_antes = Agente.objects.count()

        resp = self.client.post("/importar-csv/", data={"archivo_csv": archivo})

        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "columna obligatoria")
        self.assertEqual(Agente.objects.count(), total_agentes_antes)

    def test_rol_bedelia_unificado_y_credenciales_demostracion_login(self):
        """
        Valida que el rol de Bedelía esté unificado (sin diferenciar Bedelía Tarde / Noche):
        1. login.html muestra 'Bedelía' de forma unificada (no muestra 'Bedelía Tarde' ni 'Bedelía Noche').
        2. El comando cargar_datos_iniciales crea o actualiza los usuarios con su rol unificado.
        3. El inicio de sesión con las credenciales mostradas (meduarte / meduarte123) funciona y permite operar.
        """
        from django.core.management import call_command
        from django.contrib.auth.models import Group

        # Ejecutar carga de datos iniciales
        call_command("cargar_datos_iniciales")

        # 1. Verificar grupos en BD: 'Bedelía' existe, no existen grupos divididos por turno
        self.assertTrue(Group.objects.filter(name="Bedelía").exists())
        self.assertFalse(Group.objects.filter(name="Bedelía Tarde").exists())
        self.assertFalse(Group.objects.filter(name="Bedelía Noche").exists())

        # 2. Verificar que los usuarios de prueba tengan asignado el rol unificado
        user_bedel = User.objects.get(username="meduarte")
        self.assertTrue(user_bedel.groups.filter(name="Bedelía").exists())

        user_sosa = User.objects.get(username="msosa")
        self.assertTrue(user_sosa.groups.filter(name="Bedelía").exists())

        user_sec = User.objects.get(username="zaquino")
        self.assertTrue(user_sec.groups.filter(name="Secretaría").exists())

        # 3. Comprobar que en la pantalla de login figura 'Bedelía' y no 'Bedelía Tarde' / 'Bedelía Noche'
        with self.settings(DEBUG=True):
            resp_login_page = self.client.get("/login/")
        self.assertEqual(resp_login_page.status_code, 200)
        self.assertContains(resp_login_page, "Bedelía:")
        self.assertContains(resp_login_page, "meduarte")
        self.assertNotContains(resp_login_page, "Bedelía Tarde")
        self.assertNotContains(resp_login_page, "Bedelía Noche")

        # 4. Comprobar autenticación funcional con credenciales de Bedelía
        login_success = self.client.login(username="meduarte", password="meduarte123")
        self.assertTrue(login_success)

        # Acceso a vistas operativas de bedelía
        resp_asistencia = self.client.get("/asistencia/")
        self.assertEqual(resp_asistencia.status_code, 200)
        self.assertContains(resp_asistencia, "Asistencia Diaria")

    def test_agente_alta_baja_logica_rn03_reactivacion_y_mensajes(self):
        """
        Valida el flujo integral de gestión de docentes (RN-03 y requerimientos de usuario):
        1. Alta exitosa con redirección al Padrón de Agentes (/agentes/) y mensaje de éxito.
        2. Baja lógica (RN-03) al desmarcar 'Docente Activo', sin eliminar de BD, con mensaje de aviso y redirección.
        3. Reactivación al volver a marcar 'Docente Activo' y guardar, con mensaje de éxito y redirección.
        """
        self.client.login(username="testadmin", password="password123")
        total_inicial = Agente.objects.count()

        # 1. Alta de docente
        datos_alta = {
            "dni": "04999888",  # Preserva cero a la izquierda (RN-01)
            "legajo": "LEG-499",
            "apellido": "Castillo",
            "nombre": "Esteban",
            "situacion_revista_defecto": "TIT",
            "activo": "on",
            "email": "ecastillo@iesetyfp.edu.ar",
            "telefono": "3624-998877",
        }
        resp_alta = self.client.post("/agentes/nuevo/", data=datos_alta, follow=True)
        self.assertRedirects(resp_alta, "/agentes/")
        self.assertEqual(Agente.objects.count(), total_inicial + 1)
        agente = Agente.objects.get(dni="04999888")
        self.assertTrue(agente.activo)
        self.assertContains(resp_alta, "registrado con éxito")

        # 2. Baja lógica (RN-03): desmarcar 'activo' (no se envía 'activo' en POST)
        datos_baja = {
            "dni": agente.dni,
            "legajo": agente.legajo,
            "apellido": agente.apellido,
            "nombre": agente.nombre,
            "situacion_revista_defecto": agente.situacion_revista_defecto,
            # 'activo' ausente -> equivale a checkbox desmarcado
        }
        resp_baja = self.client.post(f"/agentes/{agente.pk}/editar/", data=datos_baja, follow=True)
        self.assertRedirects(resp_baja, "/agentes/")
        self.assertEqual(Agente.objects.count(), total_inicial + 1)  # No se borró el registro de la BD
        agente.refresh_from_db()
        self.assertFalse(agente.activo)  # En estado histórico / baja lógica
        self.assertContains(resp_baja, "archivo histórico")

        # 3. Reactivación: volver a marcar 'activo'
        datos_reactivacion = {
            "dni": agente.dni,
            "legajo": agente.legajo,
            "apellido": agente.apellido,
            "nombre": agente.nombre,
            "situacion_revista_defecto": agente.situacion_revista_defecto,
            "activo": "on",
        }
        resp_react = self.client.post(f"/agentes/{agente.pk}/editar/", data=datos_reactivacion, follow=True)
        self.assertRedirects(resp_react, "/agentes/")
        self.assertEqual(Agente.objects.count(), total_inicial + 1)
        agente.refresh_from_db()
        self.assertTrue(agente.activo)  # Reactivado
        self.assertContains(resp_react, "actualizado correctamente")

    def test_agente_errores_formulario_visibles_sin_fallo_silencioso(self):
        """
        Valida que si ocurre un error de validación en el formulario de agente (alta o edición),
        los errores se muestren de forma clara y visible en pantalla (código 200) sin fallar silenciosamente.
        """
        self.client.login(username="testadmin", password="password123")
        docente_existente = Agente.objects.create(
            dni="28111222",
            legajo="LEG-281",
            apellido="Prueba",
            nombre="Existente",
            situacion_revista_defecto="TIT",
            activo=True
        )

        # Intento de alta con DNI duplicado
        datos_invalidos = {
            "dni": docente_existente.dni,
            "legajo": "LEG-DUP",
            "apellido": "Duplicado",
            "nombre": "Prueba",
            "situacion_revista_defecto": "INT",
            "activo": "on",
        }
        resp = self.client.post("/agentes/nuevo/", data=datos_invalidos)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Por favor corrija los siguientes errores")
        self.assertContains(resp, f"Ya existe un docente registrado con el DNI {docente_existente.dni}")
