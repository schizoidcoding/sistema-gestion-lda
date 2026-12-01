"""Pruebas de los puntos críticos (P0): robustez, roles, bajas por POST,
grilla con franjas y bitácora inmutable."""
from datetime import date, time

from django.contrib.auth.models import Group, User
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..models import (
    Agente, Auditoria, AuditoriaInmutableError, Carrera, Designacion,
    HorarioDesignacion, Materia,
)
from ..permisos import GRUPO_ADMIN, GRUPO_BEDELIA, GRUPO_SECRETARIA
from ..services import registrar_auditoria
from ..utils import get_client_ip, parse_fecha, parse_int, parse_mes_anio

BASURA = ["abc", "", "-1", "0", "13", "99999999999999999999", "2026-02-30", "%00", "<script>alert(1)</script>", "' OR 1=1 --"]


def crear_usuario(username, grupo=None, superuser=False):
    if superuser:
        u = User.objects.create_superuser(username, f"{username}@x.com", "clave12345")
    else:
        u = User.objects.create_user(username, password="clave12345")
        if grupo:
            u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    return u


class BaseP0(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bedelia = crear_usuario("bed", GRUPO_BEDELIA)
        cls.secretaria = crear_usuario("sec", GRUPO_SECRETARIA)
        cls.admin = crear_usuario("adm", GRUPO_ADMIN)
        cls.superu = crear_usuario("root", superuser=True)
        cls.sin_rol = crear_usuario("norol")
        cls.carrera = Carrera.objects.create(codigo="TEC-DS", nombre="Tecnicatura en Desarrollo de Software")
        cls.materia = Materia.objects.create(carrera=cls.carrera, nombre="Programación III", anio_cursada=3, horas_semanales=4)
        cls.agente = Agente.objects.create(dni="04812345", legajo="L-1", apellido="Pérez", nombre="Ana")
        cls.desig = Designacion.objects.create(agente=cls.agente, materia=cls.materia, dia_semana="Lunes", horas_catedra=4, activo=True)

    def cliente(self, usuario):
        c = Client(raise_request_exception=False)
        c.force_login(usuario)
        return c


# ===================================================================== P0-1
class RobustezParametrosTests(BaseP0):
    def urls_get(self):
        a, d, c = self.agente.pk, self.desig.pk, self.carrera.pk
        return [
            reverse("dashboard"), reverse("asistencia_diaria"), reverse("procesamiento_mensual"),
            reverse("exportar_excel_mensual"), reverse("agentes_list"), reverse("agente_detail", args=[a]),
            reverse("agente_edit", args=[a]), reverse("agente_create"), reverse("designaciones_list"),
            reverse("designacion_create"), reverse("suplencia_create"), reverse("designacion_detail", args=[d]),
            reverse("designacion_edit", args=[d]), reverse("carreras_list"), reverse("carrera_create"),
            reverse("carrera_edit", args=[c]), reverse("materias_list"), reverse("materia_create"),
            reverse("licencias_list"), reverse("calendario"), reverse("alertas"), reverse("importar_csv"),
            reverse("consultas"), reverse("auditoria"),
            reverse("recepcion_formulario", args=[a, "2026-03-03"]),
        ]

    def test_ninguna_url_get_devuelve_500_con_parametros_basura(self):
        claves = ["mes", "anio", "fecha", "page", "agente_id", "materia_id", "designacion_id", "estado", "q", "nivel", "next", "dias"]
        fallos = []
        for usuario in (self.secretaria, self.bedelia):
            c = self.cliente(usuario)
            for url in self.urls_get():
                for valor in BASURA:
                    qs = "&".join(f"{k}={valor}" for k in claves)
                    r = c.get(f"{url}?{qs}")
                    if r.status_code >= 500:
                        fallos.append((usuario.username, url, valor, r.status_code))
        self.assertEqual(fallos, [], f"URLs con error 500: {fallos[:10]}")

    def test_rutas_con_fecha_o_pk_basura_no_dan_500(self):
        c = self.cliente(self.secretaria)
        for valor in ["zzzz", "2026-13-45", "0000-00-00", "<b>"]:
            r = c.get(reverse("recepcion_formulario", args=[self.agente.pk, valor]))
            self.assertLess(r.status_code, 500, valor)
        self.assertEqual(c.get("/agentes/99999999/").status_code, 404)

    def test_ninguna_url_post_devuelve_500_con_datos_basura(self):
        c = self.cliente(self.secretaria)
        destinos = [
            reverse("asistencia_diaria"), reverse("procesamiento_mensual"), reverse("calendario"),
            reverse("agente_create"), reverse("designacion_create"), reverse("suplencia_create"),
            reverse("carrera_create"), reverse("materia_create"), reverse("importar_csv"),
            reverse("agente_edit", args=[self.agente.pk]), reverse("designacion_edit", args=[self.desig.pk]),
            reverse("recepcion_formulario", args=[self.agente.pk, "2026-03-03"]),
        ]
        campos = ["agente_id", "estado", "dias", "fecha", "mes", "anio", "accion", "tipo_licencia_id",
                  "suplente_id", "fecha_desde", "fecha_hasta", "formulario_numero", "descripcion", "tipo", "dni", "agente", "materia"]
        fallos = []
        for url in destinos:
            for valor in BASURA:
                r = c.post(url, {k: valor for k in campos})
                if r.status_code >= 500:
                    fallos.append((url, valor, r.status_code))
        self.assertEqual(fallos, [], f"POST con error 500: {fallos[:10]}")

    def test_mes_fuera_de_rango_cae_al_mes_actual_y_no_genera_excel_invalido(self):
        c = self.cliente(self.secretaria)
        r = c.get(reverse("exportar_excel_mensual") + "?mes=13&anio=2026")
        hoy = date.today()
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"_2026_{hoy.month:02d}.xlsx", r["Content-Disposition"])

    def test_utilidades_parse(self):
        self.assertEqual(parse_int("7", 0, 1, 12), 7)
        self.assertEqual(parse_int("abc", 5), 5)
        self.assertEqual(parse_int("13", 5, 1, 12), 5)
        self.assertEqual(parse_int(None, 9), 9)
        self.assertEqual(parse_fecha("2026-02-28"), date(2026, 2, 28))
        self.assertIsNone(parse_fecha("2026-02-30"))
        self.assertEqual(parse_fecha("xx", date(2026, 1, 1)), date(2026, 1, 1))
        req = RequestFactory().get("/", {"mes": "abc", "anio": "1"})
        hoy = date.today()
        self.assertEqual(parse_mes_anio(req), (hoy.month, hoy.year))


# ===================================================================== P0-2
class GrillaFranjasTests(BaseP0):
    def test_grilla_no_cae_si_dia_semana_legacy_es_none(self):
        Designacion.objects.filter(pk=self.desig.pk).update(dia_semana=None)
        r = self.cliente(self.secretaria).get("/asistencia/?fecha=2026-11-09")
        self.assertEqual(r.status_code, 200)

    def test_catedra_de_dos_dias_aparece_en_ambos_dias(self):
        for dia in ("Lunes", "Miércoles"):
            HorarioDesignacion.objects.create(designacion=self.desig, dia_semana=dia, hora_inicio=time(18, 30), hora_fin=time(20, 30), horas_catedra=2)
        c = self.cliente(self.secretaria)
        for fecha in ("2026-11-09", "2026-11-11"):   # lunes y miércoles
            r = c.get(f"/asistencia/?fecha={fecha}")
            self.assertEqual(r.status_code, 200)
            fila = next(f for f in r.context["filas"] if f["agente"].pk == self.agente.pk)
            self.assertTrue(fila["tiene_catedra_hoy"], fecha)
            self.assertEqual(fila["horas_hoy"], 2)
        r = c.get("/asistencia/?fecha=2026-11-10")   # martes: sin cátedra -> ya no se lista (cambio 18)
        self.assertFalse([f for f in r.context["filas"] if f["agente"].pk == self.agente.pk])

    def test_recepcion_formulario_usa_franjas_del_dia(self):
        HorarioDesignacion.objects.create(designacion=self.desig, dia_semana="Miércoles", hora_inicio=time(18, 30), hora_fin=time(20, 30), horas_catedra=2)
        r = self.cliente(self.secretaria).get(reverse("recepcion_formulario", args=[self.agente.pk, "2026-11-11"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["catedras_hoy"]), 1)


# ===================================================================== P0-3
class RolesTests(BaseP0):
    def setUp(self):
        a, d, c = self.agente.pk, self.desig.pk, self.carrera.pk
        self.operativas = [reverse("dashboard"), reverse("asistencia_diaria"), reverse("consultas"), reverse("alertas"),
                           reverse("calendario"), reverse("agentes_list"), reverse("agente_detail", args=[a]),
                           reverse("designaciones_list"), reverse("designacion_detail", args=[d]), reverse("suplencia_create"),
                           reverse("recepcion_formulario", args=[a, "2026-03-03"])]
        self.gestion = [reverse("procesamiento_mensual"), reverse("exportar_excel_mensual"), reverse("agente_create"),
                        reverse("agente_edit", args=[a]), reverse("designacion_create"), reverse("designacion_edit", args=[d]),
                        reverse("carreras_list"), reverse("carrera_create"), reverse("carrera_edit", args=[c]),
                        reverse("materias_list"), reverse("materia_create"), reverse("licencias_list"), reverse("importar_csv")]
        self.auditoria = [reverse("auditoria")]

    def assertAcceso(self, usuario, urls, permitido):
        c = self.cliente(usuario)
        for url in urls:
            codigo = c.get(url).status_code
            if permitido:
                self.assertEqual(codigo, 200, f"{usuario.username} debía entrar a {url}")
            else:
                self.assertEqual(codigo, 403, f"{usuario.username} NO debía entrar a {url}")

    def test_bedelia(self):
        self.assertAcceso(self.bedelia, self.operativas, True)
        self.assertAcceso(self.bedelia, self.gestion + self.auditoria, False)

    def test_secretaria(self):
        self.assertAcceso(self.secretaria, self.operativas + self.gestion + self.auditoria, True)

    def test_administracion_y_superusuario(self):
        for u in (self.admin, self.superu):
            self.assertAcceso(u, self.operativas + self.gestion + self.auditoria, True)

    def test_usuario_sin_rol_no_accede_a_nada(self):
        self.assertAcceso(self.sin_rol, self.operativas + self.gestion + self.auditoria, False)

    def test_sin_sesion_redirige_al_login(self):
        c = Client()
        for url in self.operativas + self.gestion + self.auditoria:
            r = c.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/login", r["Location"])

    def test_bedelia_no_puede_postear_acciones_de_gestion(self):
        c = self.cliente(self.bedelia)
        self.assertEqual(c.post(reverse("carrera_create"), {"codigo": "X", "nombre": "Y"}).status_code, 403)
        self.assertEqual(c.post(reverse("procesamiento_mensual") + "?mes=3&anio=2026").status_code, 403)
        self.assertEqual(c.post(reverse("calendario"), {"fecha": "2026-12-08", "descripcion": "X", "tipo": "FERIADO"}).status_code, 403)
        self.assertFalse(Carrera.objects.filter(codigo="X").exists())

    def test_menu_oculta_opciones_segun_rol(self):
        html_bed = self.cliente(self.bedelia).get(reverse("dashboard")).content.decode()
        self.assertNotIn(reverse("auditoria"), html_bed)
        self.assertNotIn(reverse("carreras_list"), html_bed)
        self.assertNotIn(reverse("procesamiento_mensual"), html_bed)
        self.assertIn(reverse("asistencia_diaria"), html_bed)
        html_sec = self.cliente(self.secretaria).get(reverse("dashboard")).content.decode()
        self.assertIn(reverse("auditoria"), html_sec)
        self.assertNotIn(reverse("usuarios_list"), html_sec)
        html_adm = self.cliente(self.superu).get(reverse("dashboard")).content.decode()
        self.assertIn(reverse("usuarios_list"), html_adm)  # P1-9: pantalla propia de usuarios

    def test_pagina_403_amigable(self):
        r = self.cliente(self.bedelia).get(reverse("auditoria"))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "Acceso denegado", status_code=403)


# ===================================================================== P0-4
class BajasPorPostTests(BaseP0):
    def test_get_a_las_bajas_devuelve_405_y_no_modifica_nada(self):
        c = self.cliente(self.secretaria)
        self.assertEqual(c.get(reverse("carrera_baja", args=[self.carrera.pk])).status_code, 405)
        self.assertEqual(c.get(reverse("designacion_baja", args=[self.desig.pk])).status_code, 405)
        self.carrera.refresh_from_db(); self.desig.refresh_from_db()
        self.assertTrue(self.carrera.activo)
        self.assertTrue(self.desig.activo)

    def test_post_da_de_baja_logica_y_audita(self):
        c = self.cliente(self.secretaria)
        self.assertEqual(c.post(reverse("carrera_baja", args=[self.carrera.pk])).status_code, 302)
        self.assertEqual(c.post(reverse("designacion_baja", args=[self.desig.pk])).status_code, 302)
        self.carrera.refresh_from_db(); self.desig.refresh_from_db()
        self.assertFalse(self.carrera.activo)
        self.assertFalse(self.desig.activo)
        self.assertTrue(Designacion.objects.filter(pk=self.desig.pk).exists())   # baja lógica, no física
        self.assertTrue(Auditoria.objects.filter(accion="BAJA_LOGICA_CARRERA").exists())
        self.assertTrue(Auditoria.objects.filter(accion="BAJA_LOGICA_DESIGNACION").exists())

    def test_bedelia_no_puede_dar_de_baja(self):
        c = self.cliente(self.bedelia)
        self.assertEqual(c.post(reverse("carrera_baja", args=[self.carrera.pk])).status_code, 403)
        self.assertEqual(c.post(reverse("designacion_baja", args=[self.desig.pk])).status_code, 403)

    def test_baja_exige_token_csrf(self):
        c = Client(enforce_csrf_checks=True, raise_request_exception=False)
        c.force_login(self.secretaria)
        self.assertEqual(c.post(reverse("carrera_baja", args=[self.carrera.pk])).status_code, 403)
        self.carrera.refresh_from_db()
        self.assertTrue(self.carrera.activo)

    def test_redireccion_next_externa_es_ignorada(self):
        c = self.cliente(self.secretaria)
        r = c.post(reverse("designacion_baja", args=[self.desig.pk]), {"next": "https://evil.example/robo"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], reverse("designaciones_list"))
        d2 = Designacion.objects.create(agente=self.agente, materia=self.materia, dia_semana="Martes", horas_catedra=2)
        r = c.post(reverse("designacion_baja", args=[d2.pk]), {"next": "//evil.example"})
        self.assertEqual(r["Location"], reverse("designaciones_list"))

    def test_botones_de_baja_en_plantillas_son_formularios_post(self):
        c = self.cliente(self.secretaria)
        html = c.get(reverse("carreras_list")).content.decode()
        self.assertIn(f'action="{reverse("carrera_baja", args=[self.carrera.pk])}"', html)
        self.assertIn("csrfmiddlewaretoken", html)
        self.assertNotIn(f'href="{reverse("carrera_baja", args=[self.carrera.pk])}"', html)


# ===================================================================== P0-5
class AuditoriaInmutableTests(BaseP0):
    def setUp(self):
        registrar_auditoria(self.secretaria, "PRUEBA", "detalle original", ip="10.0.0.1")
        self.registro = Auditoria.objects.get(accion="PRUEBA")

    def test_se_puede_agregar_pero_no_modificar(self):
        self.registro.detalles = "alterado"
        with self.assertRaises(AuditoriaInmutableError):
            self.registro.save()
        self.assertEqual(Auditoria.objects.get(pk=self.registro.pk).detalles, "detalle original")

    def test_no_se_puede_borrar_un_registro(self):
        with self.assertRaises(AuditoriaInmutableError):
            self.registro.delete()
        self.assertTrue(Auditoria.objects.filter(pk=self.registro.pk).exists())

    def test_no_se_puede_modificar_ni_borrar_en_masa(self):
        with self.assertRaises(AuditoriaInmutableError):
            Auditoria.objects.all().update(detalles="x")
        with self.assertRaises(AuditoriaInmutableError):
            Auditoria.objects.all().delete()
        with self.assertRaises(AuditoriaInmutableError):
            Auditoria.objects.bulk_update([self.registro], ["detalles"])
        self.assertEqual(Auditoria.objects.get(pk=self.registro.pk).detalles, "detalle original")

    def test_borrar_un_usuario_conserva_la_bitacora(self):
        self.secretaria.delete()
        self.registro.refresh_from_db()
        self.assertIsNone(self.registro.usuario)
        self.assertEqual(self.registro.usuario_nombre, "sec")

    def test_ip_no_se_puede_falsificar_con_x_forwarded_for(self):
        req = RequestFactory().get("/", REMOTE_ADDR="192.168.1.10", HTTP_X_FORWARDED_FOR="6.6.6.6")
        self.assertEqual(get_client_ip(req), "192.168.1.10")
        with override_settings(TRUST_X_FORWARDED_FOR=True):
            self.assertEqual(get_client_ip(req), "6.6.6.6")
            req2 = RequestFactory().get("/", REMOTE_ADDR="192.168.1.10", HTTP_X_FORWARDED_FOR="no-es-ip")
            self.assertIsNone(get_client_ip(req2))
