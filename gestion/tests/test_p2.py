"""Pruebas P2/P3: robustez de todas las rutas por rol, panel admin, restricciones de unicidad,
páginas de error, dependencias y estructura modular."""
import re
from pathlib import Path

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from .. import urls as gestion_urls
from ..models import Agente, Auditoria, Carrera, Designacion, Disposicion, Materia, NovedadAsistencia
from ..permisos import GRUPO_ADMIN, GRUPO_BEDELIA, GRUPO_SECRETARIA
from .test_p0 import BASURA, BaseP0, crear_usuario

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def rutas_de_gestion(pk=1):
    """Todas las rutas de gestion/urls.py con sus parámetros reemplazados por valores de prueba."""
    rutas = []
    for patron in gestion_urls.urlpatterns:
        ruta = str(patron.pattern)
        ruta = re.sub(r"<int:\w+>", str(pk), ruta)
        ruta = re.sub(r"<str:\w+>", "2026-03-03", ruta)
        rutas.append("/" + ruta)
    return rutas


class RobustezPorRolTests(BaseP0):
    """P2-12: ninguna ruta devuelve 500, con ningún rol, con parámetros basura, por GET ni por POST."""

    def test_todas_las_rutas_get_sin_500_para_los_tres_roles(self):
        claves = ["mes", "anio", "fecha", "page", "agente_id", "q", "estado", "usuario", "accion", "desde", "hasta", "next"]
        fallos = []
        for usuario in (self.bedelia, self.secretaria, self.admin):
            c = self.cliente(usuario)
            for url in rutas_de_gestion(self.agente.pk):
                for valor in BASURA[:4]:
                    qs = "&".join(f"{k}={valor}" for k in claves)
                    r = c.get(f"{url}?{qs}")
                    if r.status_code >= 500:
                        fallos.append((usuario.username, url, valor, r.status_code))
        self.assertEqual(fallos, [], f"Rutas con 500: {fallos[:10]}")

    def test_todas_las_rutas_post_sin_500_para_los_tres_roles(self):
        campos = ["agente_id", "estado", "dias", "fecha", "accion", "tipo_licencia_id", "suplente_id", "codigo",
                  "nombre", "dni", "username", "rol", "password1", "password2", "carrera", "materia", "carreras_adicionales"]
        fallos = []
        for usuario in (self.bedelia, self.secretaria, self.admin):
            c = self.cliente(usuario)
            for url in rutas_de_gestion(self.agente.pk):
                # Las rutas anteriores ya las cubre test_p0; acá se prueban las altas/ediciones/bajas nuevas.
                if not any(t in url for t in ("usuarios", "cargos", "licencias", "materias")):
                    continue
                for valor in BASURA[:5]:
                    r = c.post(url, {k: valor for k in campos})
                    if r.status_code >= 500:
                        fallos.append((usuario.username, url, valor, r.status_code))
        self.assertEqual(fallos, [], f"Rutas con 500: {fallos[:10]}")

    def test_matriz_de_permisos(self):
        permitidos = {
            "usuarios_list": {GRUPO_ADMIN},
            "cargos_list": {GRUPO_SECRETARIA, GRUPO_ADMIN},
            "auditoria": {GRUPO_SECRETARIA, GRUPO_ADMIN},
            "licencia_create": {GRUPO_SECRETARIA, GRUPO_ADMIN},
            "materia_create": {GRUPO_SECRETARIA, GRUPO_ADMIN},
            "agentes_list": {GRUPO_BEDELIA, GRUPO_SECRETARIA, GRUPO_ADMIN},
            "asistencia_diaria": {GRUPO_BEDELIA, GRUPO_SECRETARIA, GRUPO_ADMIN},
        }
        usuarios = {GRUPO_BEDELIA: self.bedelia, GRUPO_SECRETARIA: self.secretaria, GRUPO_ADMIN: self.admin}
        for nombre, roles_ok in permitidos.items():
            for rol, usuario in usuarios.items():
                r = self.cliente(usuario).get(reverse(nombre))
                esperado = 200 if rol in roles_ok else 403
                self.assertEqual(r.status_code, esperado, f"{nombre} con {rol}")

    def test_sin_sesion_redirige_al_login(self):
        c = Client(raise_request_exception=False)
        for nombre in ("dashboard", "usuarios_list", "cargos_list", "materias_list", "auditoria"):
            r = c.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertIn("login", r["Location"])

    def test_bajas_y_modificaciones_solo_por_post(self):
        c = self.cliente(self.admin)
        for nombre, args in (("usuario_baja", [self.bedelia.pk]), ("cargo_baja", [1]),
                             ("materia_baja", [self.materia.pk]), ("licencia_baja", [1])):
            self.assertEqual(c.get(reverse(nombre, args=args)).status_code, 405, nombre)


class AdminYSeguridadTests(TestCase):
    def test_modelos_registrados_en_el_admin(self):
        for modelo in (Agente, Carrera, Materia, Designacion, Disposicion, NovedadAsistencia, Auditoria):
            self.assertIn(modelo, admin.site._registry, modelo.__name__)

    def test_auditoria_es_de_solo_lectura_en_el_admin(self):
        ma = admin.site._registry[Auditoria]
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser("su_admin", "a@a.com", "x12345678")
        self.assertFalse(ma.has_add_permission(request))
        self.assertFalse(ma.has_change_permission(request))
        self.assertFalse(ma.has_delete_permission(request))

    def test_solo_administracion_es_staff_en_la_carga_inicial(self):
        call_command("cargar_datos_iniciales", verbosity=0)
        self.assertTrue(User.objects.get(username="admin").is_staff)
        for nombre in ("zaquino", "meduarte", "msosa"):
            self.assertFalse(User.objects.get(username=nombre).is_staff, nombre)

    def test_usuarios_operativos_no_entran_al_admin(self):
        u = crear_usuario("bed_adm", GRUPO_BEDELIA)
        c = Client()
        c.force_login(u)
        self.assertEqual(c.get("/admin/").status_code, 302)   # redirige al login del admin


class RestriccionesDeUnicidadTests(TestCase):
    def test_una_novedad_por_docente_y_fecha(self):
        ag = Agente.objects.create(dni="30111222", legajo="U1", apellido="Uno", nombre="Ana")
        from datetime import date
        NovedadAsistencia.objects.create(agente=ag, fecha=date(2026, 3, 3), estado="I")
        with self.assertRaises(IntegrityError), transaction.atomic():
            NovedadAsistencia.objects.create(agente=ag, fecha=date(2026, 3, 3), estado="P")
        with self.assertRaises(ValidationError) as ctx:
            NovedadAsistencia(agente=ag, fecha=date(2026, 3, 3), estado="P").full_clean()
        self.assertIn("RN-06", str(ctx.exception))

    def test_disposicion_unica_por_anio_y_numero(self):
        Disposicion.objects.create(anio=2026, numero=1, numero_formateado="Disp. N° 001/2026")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Disposicion.objects.create(anio=2026, numero=1, numero_formateado="Disp. N° 001/2026")


class ErroresYEstructuraTests(BaseP0):
    def test_pagina_404_propia(self):
        r = self.cliente(self.secretaria).get("/ruta-que-no-existe/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "404", status_code=404)

    def test_403_propia(self):
        r = self.cliente(self.bedelia).get(reverse("usuarios_list"))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "403", status_code=403)

    def test_estilos_en_archivo_estatico(self):
        css = BASE_DIR / "static" / "css" / "siget.css"
        self.assertTrue(css.exists())
        html = self.cliente(self.secretaria).get(reverse("dashboard")).content.decode()
        self.assertIn("css/siget.css", html)
        self.assertNotIn("--ies-primary: #17365D", html)   # ya no va embebido en cada página

    def test_requirements_sin_paquetes_sin_uso(self):
        texto = (BASE_DIR / "requirements.txt").read_text(encoding="utf-8").lower()
        for paquete in ("pandas", "numpy", "python-dateutil", "cryptography", "pillow"):
            self.assertNotIn(paquete, texto, paquete)
        self.assertIn("openpyxl", texto)

    def test_paquetes_modulares_reexportan_los_nombres_publicos(self):
        from .. import forms, services, views
        for nombre in ("HorarioService", "JustificacionService", "CoberturaLicenciaService", "registrar_auditoria",
                       "GrillaAsistenciaService", "ImportadorCSVService", "ExportadorExcelService"):
            self.assertTrue(hasattr(services, nombre), nombre)
        for nombre in ("AgenteForm", "DesignacionForm", "MateriaForm", "CargoForm", "UsuarioCrearForm", "HorarioFormSet"):
            self.assertTrue(hasattr(forms, nombre), nombre)
        for patron in gestion_urls.urlpatterns:
            self.assertTrue(callable(patron.callback), str(patron.pattern))
        self.assertTrue(hasattr(views, "asistencia_diaria_view"))
