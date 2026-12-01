"""Cobertura por licencia: la designación del docente muestra quién lo cubre y cuántos días restan.
No se crean designaciones de suplencia (SUP) al asignar un suplente por licencia."""
from datetime import date, time, timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from ..models import Agente, Carrera, Designacion, HorarioDesignacion, Materia, NovedadAsistencia, Suplencia, TipoLicencia
from ..services import CoberturaLicenciaService, JustificacionService


class CoberturaLicenciaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("adm_cob", password="Clave-segura-123")
        cls.admin.groups.add(Group.objects.get_or_create(name="Administración")[0])
        cls.carrera = Carrera.objects.create(codigo="CB", nombre="Carrera Cob")
        cls.materia = Materia.objects.create(carrera=cls.carrera, codigo="M1", nombre="Álgebra", anio_cursada=1, horas_semanales=4)
        cls.titular = Agente.objects.create(dni="40111222", legajo="T1", apellido="Titular", nombre="Tomás")
        cls.suplente = Agente.objects.create(dni="40333444", legajo="S1", apellido="Suplente", nombre="Sofía")
        cls.desig = Designacion.objects.create(agente=cls.titular, materia=cls.materia, situacion_revista="TIT", activo=True)
        for dia in ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes"):
            HorarioDesignacion.objects.create(designacion=cls.desig, dia_semana=dia, hora_inicio=time(18, 30),
                                              hora_fin=time(20, 0), horas_catedra=2, activo=True)
        cls.lic = TipoLicencia.objects.create(hoja=1, hoja_nombre="H", codigo="LC1", articulo="Art. 1", nombre="N",
                                              cuadro_destino="IL-02", activo=True)

    def justificar(self, desde, hasta, suplente=True, estado="LIC", form="F-1"):
        return JustificacionService.aplicar_justificacion(
            agente=self.titular, fecha_desde=desde, fecha_hasta=hasta, formulario_numero=form, estado=estado,
            tipo_licencia=self.lic, suplente=self.suplente if suplente else None, usuario=self.admin)

    def test_no_crea_designacion_ni_suplencia(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 20))
        self.assertFalse(Designacion.objects.filter(situacion_revista="SUP").exists())
        self.assertFalse(Suplencia.objects.exists())
        self.assertEqual(Designacion.objects.filter(agente=self.suplente).count(), 0)
        self.assertEqual(NovedadAsistencia.objects.filter(agente=self.titular, suplente=self.suplente).count(), 5)

    def test_dias_restantes_en_curso(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 20))
        info = CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 17))[self.titular.pk]
        self.assertTrue(info["en_curso"])
        self.assertEqual(info["suplente"], self.suplente)
        self.assertEqual(info["hasta"], date(2026, 11, 20))
        self.assertEqual(info["dias_restantes"], 3)
        self.assertEqual(info["formulario"], "F-1")

    def test_ultimo_dia_y_vuelta_a_la_normalidad(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 20))
        ultimo = CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 20))[self.titular.pk]
        self.assertEqual(ultimo["dias_restantes"], 0)
        # al día siguiente ya no hay cobertura: la designación vuelve a la normalidad sola
        self.assertEqual(CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 21)), {})

    def test_licencia_futura_figura_como_programada(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 20))
        info = CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 10))[self.titular.pk]
        self.assertFalse(info["en_curso"])
        self.assertEqual(info["desde"], date(2026, 11, 16))

    def test_periodo_con_fin_de_semana_es_continuo(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 27))
        info = CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 20))[self.titular.pk]
        self.assertEqual(info["hasta"], date(2026, 11, 27))
        self.assertEqual(info["dias_restantes"], 7)

    def test_sin_suplente_o_con_inasistencia_no_hay_cobertura(self):
        self.justificar(date(2026, 11, 16), date(2026, 11, 20), suplente=False)
        self.assertEqual(CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 17)), {})
        self.justificar(date(2026, 11, 16), date(2026, 11, 20), suplente=True, estado="I", form="F-2")
        self.assertEqual(CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 17)), {})

    def test_cambiar_el_suplente_actualiza_la_cobertura(self):
        otro = Agente.objects.create(dni="40555666", legajo="S2", apellido="Otro", nombre="Omar")
        self.justificar(date(2026, 11, 16), date(2026, 11, 20))
        JustificacionService.aplicar_justificacion(
            agente=self.titular, fecha_desde=date(2026, 11, 16), fecha_hasta=date(2026, 11, 20), formulario_numero="F-1",
            estado="LIC", tipo_licencia=self.lic, suplente=otro, usuario=self.admin, formulario_original="F-1")
        info = CoberturaLicenciaService.por_agentes([self.titular.pk], hoy=date(2026, 11, 17))[self.titular.pk]
        self.assertEqual(info["suplente"], otro)

    def test_pantallas_muestran_suplente_y_dias_restantes(self):
        hoy = date.today()
        self.justificar(hoy - timedelta(days=1), hoy + timedelta(days=3))
        c = self.client
        c.force_login(self.admin)
        lista = c.get(reverse("designaciones_list"))
        self.assertContains(lista, "cubierto por")
        self.assertContains(lista, "Suplente, Sofía")
        self.assertContains(lista, "restan")
        detalle = c.get(reverse("designacion_detail", args=[self.desig.pk]))
        self.assertContains(detalle, "Suplente, Sofía")
        self.assertContains(detalle, "restan")
        ficha = c.get(reverse("agente_detail", args=[self.titular.pk]))
        self.assertContains(ficha, "Suplente, Sofía")

    def test_pantallas_vuelven_a_la_normalidad_al_terminar(self):
        hoy = date.today()
        self.justificar(hoy - timedelta(days=10), hoy - timedelta(days=5))
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("designaciones_list"))
        self.assertNotContains(lista, "cubierto por")
        self.assertNotContains(lista, "Licencia programada")
