import django.db.models.deletion
from django.db import migrations, models

CARGOS_INICIALES = [
    ("101", "Docente (horas cátedra)", "DOCENTE"),
    ("201", "Bedel", "BEDEL"),
    ("301", "Secretario/a", "SECRETARIA"),
    ("401", "Rector/a", "RECTOR"),
    ("501", "Conserje", "CONSERJE"),
]


def cargar_cargos(apps, schema_editor):
    Cargo = apps.get_model("gestion", "Cargo")
    for codigo, nombre, categoria in CARGOS_INICIALES:
        Cargo.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre, "categoria": categoria, "activo": True})


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0003_migrar_horarios_existentes"),
    ]

    operations = [
        migrations.CreateModel(
            name="Cargo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("codigo", models.CharField(max_length=10, unique=True, verbose_name="Código de Cargo (numérico)")),
                ("nombre", models.CharField(max_length=120, unique=True, verbose_name="Nombre del Cargo")),
                ("categoria", models.CharField(
                    choices=[("DOCENTE", "Docente"), ("BEDEL", "Bedel"), ("SECRETARIA", "Secretaría"),
                             ("RECTOR", "Rectoría"), ("CONSERJE", "Conserje"), ("OTRO", "Otro")],
                    default="DOCENTE", max_length=15, verbose_name="Categoría")),
                ("activo", models.BooleanField(default=True, verbose_name="Activo")),
                ("creado_en", models.DateTimeField(auto_now_add=True)),
                ("modificado_en", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Cargo",
                "verbose_name_plural": "Cargos",
                "ordering": ["categoria", "nombre"],
            },
        ),
        migrations.AddField(
            model_name="designacion",
            name="cargo",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="designaciones", to="gestion.cargo", verbose_name="Cargo"),
        ),
        migrations.AddField(
            model_name="materia",
            name="carreras_adicionales",
            field=models.ManyToManyField(blank=True, related_name="materias_compartidas", to="gestion.carrera",
                                         verbose_name="Otras carreras donde se dicta"),
        ),
        migrations.RunPython(cargar_cargos, migrations.RunPython.noop),
    ]
