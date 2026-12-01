from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("gestion", "0004_cargo_materia_carreras_adicionales"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="novedadasistencia",
            unique_together=set(),
        ),
        migrations.AlterUniqueTogether(
            name="disposicion",
            unique_together=set(),
        ),
        migrations.AddConstraint(
            model_name="novedadasistencia",
            constraint=models.UniqueConstraint(
                fields=("agente", "fecha"),
                name="uniq_novedad_agente_fecha",
                violation_error_message="Ya existe una novedad de asistencia para este docente en esa fecha (RN-06).",
            ),
        ),
        migrations.AddConstraint(
            model_name="disposicion",
            constraint=models.UniqueConstraint(
                fields=("anio", "numero"),
                name="uniq_disposicion_anio_numero",
                violation_error_message="Ya existe una disposición con ese año y número correlativo.",
            ),
        ),
    ]
