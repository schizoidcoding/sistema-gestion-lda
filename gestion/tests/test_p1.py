"""Pruebas de los cambios P1 (no ejecutadas en el entorno de desarrollo del parche: correr `python manage.py test gestion.test_p1`)."""
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from ..models import Auditoria
from ..validators import validar_certificado, validar_cuil, validar_dni, validar_telefono


class ValidadoresTests(SimpleTestCase):
    def test_dni(self):
        self.assertEqual(validar_dni("04.812.345"), "04812345")
        for malo in ("", "abc", "123456", "123456789", "12.34a.567"):
            with self.assertRaises(ValidationError):
                validar_dni(malo)

    def test_cuil_telefono(self):
        self.assertEqual(validar_cuil("20123456789"), "20-12345678-9")
        with self.assertRaises(ValidationError):
            validar_cuil("123")
        with self.assertRaises(ValidationError):
            validar_telefono("abc")

    def test_certificado(self):
        ok = SimpleUploadedFile("cert.PDF", b"%PDF-1.4 x")
        self.assertTrue(validar_certificado(ok).name.endswith(".pdf"))
        with self.assertRaises(ValidationError):
            validar_certificado(SimpleUploadedFile("virus.pdf", b"MZ\x90\x00"))
        with self.assertRaises(ValidationError):
            validar_certificado(SimpleUploadedFile("a.exe", b"%PDF-"))
        with self.assertRaises(ValidationError):
            validar_certificado(SimpleUploadedFile("a.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024)))


class UsuariosYAuditoriaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for g in ("Bedelía", "Secretaría", "Administración"):
            Group.objects.get_or_create(name=g)
        cls.admin = User.objects.create_user("adm", password="Clave-segura-123")
        cls.admin.groups.add(Group.objects.get(name="Administración"))
        cls.bedel = User.objects.create_user("bed", password="Clave-segura-123")
        cls.bedel.groups.add(Group.objects.get(name="Bedelía"))

    def test_solo_admin_gestiona_usuarios(self):
        self.client.login(username="bed", password="Clave-segura-123")
        self.assertIn(self.client.get(reverse("usuarios_list")).status_code, (302, 403))
        self.client.login(username="adm", password="Clave-segura-123")
        self.assertEqual(self.client.get(reverse("usuarios_list")).status_code, 200)

    def test_no_se_desactiva_a_si_mismo(self):
        self.client.login(username="adm", password="Clave-segura-123")
        self.client.post(reverse("usuario_baja", args=[self.admin.pk]))
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_baja_y_auditoria(self):
        self.client.login(username="adm", password="Clave-segura-123")
        self.client.post(reverse("usuario_baja", args=[self.bedel.pk]))
        self.bedel.refresh_from_db()
        self.assertFalse(self.bedel.is_active)
        self.assertTrue(Auditoria.objects.filter(accion="USUARIO_BAJA").exists())

    def test_login_y_login_fallido_auditados(self):
        self.client.post(reverse("login"), {"username": "adm", "password": "mala"})
        self.assertTrue(Auditoria.objects.filter(accion="LOGIN_FALLIDO").exists())
        self.client.login(username="adm", password="Clave-segura-123")
        self.client.logout()
        self.assertTrue(Auditoria.objects.filter(accion="CIERRE_SESION").exists())

    def test_filtros_auditoria(self):
        self.client.login(username="adm", password="Clave-segura-123")
        r = self.client.get(reverse("auditoria"), {"accion": "NO_EXISTE", "desde": "no-fecha"})
        self.assertEqual(r.status_code, 200)

    @override_settings(DEBUG=False)
    def test_media_requiere_login(self):
        self.client.logout()
        self.assertEqual(self.client.get("/media/certificados/x.pdf").status_code, 302)


# ---------------------------------------------------------------- Cambios del txt
from datetime import date, time  # noqa: E402

from ..models import Agente, Designacion, HorarioDesignacion, Materia, Carrera, NovedadAsistencia, Suplencia  # noqa: E402
from ..utils import filtrar_sin_acentos, normalizar_texto  # noqa: E402


class CambiosSigetTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("adm2", password="Clave-segura-123")
        cls.user.groups.add(Group.objects.get_or_create(name="Administración")[0])
        cls.carrera = Carrera.objects.create(codigo="X", nombre="Carrera X")
        cls.materia = Materia.objects.create(carrera=cls.carrera, nombre="Álgebra", anio_cursada=1, horas_semanales=4)
        cls.con = Agente.objects.create(dni="11111111", legajo="L1", apellido="Pérez", nombre="Ana")
        cls.sin = Agente.objects.create(dni="22222222", legajo="L2", apellido="Gómez", nombre="Luis")
        d = Designacion.objects.create(agente=cls.con, materia=cls.materia, situacion_revista="TIT", activo=True)
        HorarioDesignacion.objects.create(designacion=d, dia_semana="Martes", hora_inicio=time(18), hora_fin=time(20),
                                          horas_catedra=2, activo=True)

    def setUp(self):
        self.client.login(username="adm2", password="Clave-segura-123")

    def test_busqueda_sin_acentos(self):
        self.assertEqual(normalizar_texto("PÉREZ"), "perez")
        self.assertEqual(filtrar_sin_acentos(Agente.objects.all(), "perez", ["apellido"]).count(), 1)
        r = self.client.get("/agentes/", {"q": "gomez"})
        self.assertContains(r, "Gómez")
        self.assertNotContains(r, "Pérez")

    def test_grilla_solo_docentes_con_catedra_y_finde_no_laboral(self):
        martes = "2026-11-17"
        ids = [f["agente"].id for f in self.client.get("/asistencia/", {"fecha": martes}).context["filas"]]
        self.assertEqual(ids, [self.con.id])
        sabado = self.client.get("/asistencia/", {"fecha": "2026-11-21"})
        self.assertEqual(sabado.context["filas"], [])
        self.assertContains(sabado, "Día no laboral")
        r = self.client.post("/asistencia/?fecha=2026-11-21", {"agente_id": self.con.pk, "estado": "I", "ajax": "1"},
                             HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(r.status_code, 400)

    def test_excel_diario(self):
        r = self.client.get("/asistencia/exportar-excel/", {"fecha": "2026-11-17"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])

    def test_designacion_rechaza_fin_de_semana_y_cargo_no_numerico(self):
        from ..forms import DesignacionForm
        base = {"agente": self.sin.pk, "materia": self.materia.pk, "situacion_revista": "TIT", "horas_catedra": 2,
                "hora_inicio": "18:00", "hora_fin": "20:00", "activo": "on"}
        f = DesignacionForm(data={**base, "dia_semana": "Sábado", "cargo_codigo": "101"})
        self.assertFalse(f.is_valid())
        self.assertIn("dia_semana", f.errors)
        f = DesignacionForm(data={**base, "dia_semana": "Lunes", "cargo_codigo": "abc"})
        self.assertIn("cargo_codigo", f.errors)

    def test_carrera_max_5_anios(self):
        from ..forms import CarreraForm
        self.assertFalse(CarreraForm(data={"codigo": "Z", "nombre": "Z", "duracion_anios": 6, "activo": "on"}).is_valid())

    def test_licencia_alta_edicion(self):
        r = self.client.post("/licencias/nueva/", {"hoja": 1, "hoja_nombre": "H1", "articulo": "Art. 1", "codigo": "nuevo1",
                                                   "nombre": "Prueba", "cuadro_destino": "IL-02", "activo": "on"})
        self.assertEqual(r.status_code, 302)
        from ..models import TipoLicencia
        self.assertTrue(TipoLicencia.objects.filter(codigo="NUEVO1").exists())


class CargosYMateriasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("adm3", password="Clave-segura-123")
        cls.user.groups.add(Group.objects.get_or_create(name="Administración")[0])
        cls.c1 = Carrera.objects.create(codigo="C1", nombre="Carrera Uno")
        cls.c2 = Carrera.objects.create(codigo="C2", nombre="Carrera Dos")

    def setUp(self):
        self.client.login(username="adm3", password="Clave-segura-123")

    def test_cargos_iniciales_y_crud(self):
        from ..models import Cargo
        self.assertTrue(Cargo.objects.filter(categoria="BEDEL").exists())
        r = self.client.post("/cargos/nuevo/", {"codigo": "601", "nombre": "Preceptor", "categoria": "OTRO", "activo": "on"})
        self.assertEqual(r.status_code, 302)
        cargo = Cargo.objects.get(codigo="601")
        r = self.client.post("/cargos/nuevo/", {"codigo": "abc", "nombre": "Otro", "categoria": "OTRO"})
        self.assertEqual(r.status_code, 200)  # código no numérico: vuelve con error
        self.client.post(f"/cargos/{cargo.pk}/baja/")
        cargo.refresh_from_db()
        self.assertFalse(cargo.activo)

    def test_designacion_toma_codigo_del_cargo(self):
        from ..forms import DesignacionForm
        from ..models import Cargo
        ag = Agente.objects.create(dni="33333333", legajo="L3", apellido="Ruiz", nombre="Eva")
        mat = Materia.objects.create(carrera=self.c1, nombre="M", anio_cursada=1, horas_semanales=2)
        bedel = Cargo.objects.get(categoria="BEDEL")
        f = DesignacionForm(data={"agente": ag.pk, "materia": mat.pk, "cargo": bedel.pk, "situacion_revista": "TIT",
                                  "dia_semana": "Lunes", "hora_inicio": "18:00", "hora_fin": "20:00",
                                  "horas_catedra": 2, "activo": "on",
                                  "vigencia_desde": "SIN INICIO", "vigencia_hasta": "SIN TERMINO"})
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.cleaned_data["cargo_codigo"], bedel.codigo)

    def test_materia_en_varias_carreras(self):
        r = self.client.post("/materias/nueva/", {"carrera": self.c1.pk, "carreras_adicionales": [self.c1.pk, self.c2.pk],
                                                  "codigo": "MAT-1", "nombre": "Inglés", "anio_cursada": 1,
                                                  "horas_semanales": 3, "activo": "on"})
        self.assertEqual(r.status_code, 302)
        m = Materia.objects.get(codigo="MAT-1")
        self.assertEqual([c.codigo for c in m.todas_las_carreras], ["C1", "C2"])  # la principal no se duplica
