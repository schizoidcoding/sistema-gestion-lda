"""CRUD de espacios curriculares: alta, edición, baja lógica por POST y varias carreras con casillas."""
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from ..models import Agente, Auditoria, Carrera, Designacion, Materia


class MateriasCrudTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for g in ("Bedelía", "Secretaría", "Administración"):
            Group.objects.get_or_create(name=g)
        cls.sec = User.objects.create_user("sec_m", password="Clave-segura-123")
        cls.sec.groups.add(Group.objects.get(name="Secretaría"))
        cls.bed = User.objects.create_user("bed_m", password="Clave-segura-123")
        cls.bed.groups.add(Group.objects.get(name="Bedelía"))
        cls.c1 = Carrera.objects.create(codigo="C1", nombre="Carrera Uno")
        cls.c2 = Carrera.objects.create(codigo="C2", nombre="Carrera Dos")
        cls.c3 = Carrera.objects.create(codigo="C3", nombre="Carrera Tres")
        cls.materia = Materia.objects.create(carrera=cls.c1, codigo="MAT-1", nombre="Inglés", anio_cursada=1, horas_semanales=3)

    def datos(self, **extra):
        base = {"carrera": self.c1.pk, "codigo": "MAT-1", "nombre": "Inglés", "anio_cursada": 1,
                "horas_semanales": 3, "activo": "on"}
        base.update(extra)
        return base

    def test_formulario_usa_casillas_para_las_carreras_adicionales(self):
        self.client.force_login(self.sec)
        html = self.client.get(reverse("materia_create")).content.decode()
        self.assertIn('type="checkbox"', html)
        self.assertIn('name="carreras_adicionales"', html)
        self.assertNotIn("<select name=\"carreras_adicionales\"", html)

    def test_editar_materia_y_carreras_adicionales(self):
        self.client.force_login(self.sec)
        url = reverse("materia_edit", args=[self.materia.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Editar Asignatura")
        r = self.client.post(url, self.datos(nombre="Inglés Técnico", horas_semanales=4,
                                             carreras_adicionales=[self.c1.pk, self.c2.pk, self.c3.pk]))
        self.assertEqual(r.status_code, 302)
        self.materia.refresh_from_db()
        self.assertEqual(self.materia.nombre, "Inglés Técnico")
        self.assertEqual(self.materia.horas_semanales, 4)
        # la carrera principal no se repite como adicional
        self.assertEqual({c.codigo for c in self.materia.carreras_adicionales.all()}, {"C2", "C3"})
        self.assertEqual([c.codigo for c in self.materia.todas_las_carreras], ["C1", "C2", "C3"])
        self.assertTrue(Auditoria.objects.filter(accion="MODIFICACION_MATERIA").exists())
        # se pueden destildar
        self.client.post(url, self.datos(carreras_adicionales=[self.c3.pk]))
        self.assertEqual({c.codigo for c in self.materia.carreras_adicionales.all()}, {"C3"})

    def test_edicion_rechaza_valores_negativos(self):
        self.client.force_login(self.sec)
        r = self.client.post(reverse("materia_edit", args=[self.materia.pk]), self.datos(horas_semanales=-2))
        self.assertEqual(r.status_code, 200)
        self.materia.refresh_from_db()
        self.assertEqual(self.materia.horas_semanales, 3)

    def test_baja_solo_por_post_y_reactivacion(self):
        self.client.force_login(self.sec)
        url = reverse("materia_baja", args=[self.materia.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.materia.refresh_from_db()
        self.assertTrue(self.materia.activo)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.materia.refresh_from_db()
        self.assertFalse(self.materia.activo)
        self.assertTrue(Materia.objects.filter(pk=self.materia.pk).exists())   # baja lógica, no física
        self.assertTrue(Auditoria.objects.filter(accion="BAJA_LOGICA_MATERIA").exists())
        self.client.post(url)
        self.materia.refresh_from_db()
        self.assertTrue(self.materia.activo)
        self.assertTrue(Auditoria.objects.filter(accion="REACTIVACION_MATERIA").exists())

    def test_no_se_da_de_baja_con_designaciones_activas(self):
        ag = Agente.objects.create(dni="30111222", legajo="LM", apellido="Docente", nombre="Dora")
        Designacion.objects.create(agente=ag, materia=self.materia, situacion_revista="TIT", activo=True)
        self.client.force_login(self.sec)
        self.client.post(reverse("materia_baja", args=[self.materia.pk]))
        self.materia.refresh_from_db()
        self.assertTrue(self.materia.activo)

    def test_bedelia_no_puede_editar_ni_dar_de_baja(self):
        self.client.force_login(self.bed)
        self.assertEqual(self.client.get(reverse("materia_edit", args=[self.materia.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("materia_baja", args=[self.materia.pk])).status_code, 403)

    def test_listado_ofrece_editar_y_baja_por_post(self):
        self.materia.carreras_adicionales.add(self.c2)
        self.client.force_login(self.sec)
        html = self.client.get(reverse("materias_list")).content.decode()
        self.assertIn(reverse("materia_edit", args=[self.materia.pk]), html)
        self.assertIn(f'action="{reverse("materia_baja", args=[self.materia.pk])}"', html)
        self.assertIn("+ C2", html)

    def test_designacion_solo_ofrece_materias_activas(self):
        from ..forms import DesignacionForm
        inactiva = Materia.objects.create(carrera=self.c1, codigo="X", nombre="Vieja", anio_cursada=1,
                                          horas_semanales=2, activo=False)
        ids = set(DesignacionForm().fields["materia"].queryset.values_list("pk", flat=True))
        self.assertIn(self.materia.pk, ids)
        self.assertNotIn(inactiva.pk, ids)
