"""Panel /admin/ (solo Administración: is_staff). La bitácora es de solo lectura (RF-20)."""
from django.contrib import admin

from .models import (
    Agente, Auditoria, Cargo, Carrera, Designacion, Disposicion, Feriado,
    HorarioDesignacion, Materia, NovedadAsistencia, RenglonMensual, Suplencia, TipoLicencia,
)


@admin.register(Carrera)
class CarreraAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "duracion_anios", "activo")
    search_fields = ("codigo", "nombre")
    list_filter = ("activo",)


@admin.register(Materia)
class MateriaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "carrera", "anio_cursada", "horas_semanales", "activo")
    search_fields = ("nombre", "codigo")
    list_filter = ("activo", "carrera")
    filter_horizontal = ("carreras_adicionales",)


@admin.register(Cargo)
class CargoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "nombre", "categoria", "activo")
    search_fields = ("codigo", "nombre")
    list_filter = ("categoria", "activo")


@admin.register(Agente)
class AgenteAdmin(admin.ModelAdmin):
    list_display = ("apellido", "nombre", "dni", "legajo", "activo")
    search_fields = ("apellido", "nombre", "dni", "legajo")
    list_filter = ("activo",)


class HorarioInline(admin.TabularInline):
    model = HorarioDesignacion
    extra = 0


@admin.register(Designacion)
class DesignacionAdmin(admin.ModelAdmin):
    list_display = ("agente", "materia", "cargo", "situacion_revista", "activo")
    search_fields = ("agente__apellido", "agente__dni", "materia__nombre")
    list_filter = ("situacion_revista", "activo")
    inlines = [HorarioInline]


@admin.register(Suplencia)
class SuplenciaAdmin(admin.ModelAdmin):
    list_display = ("designacion_suplente", "designacion_cubierta", "motivo", "fecha_desde", "fecha_hasta", "activo")
    list_filter = ("motivo", "activo")


@admin.register(TipoLicencia)
class TipoLicenciaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "articulo", "nombre", "cuadro_destino", "activo")
    search_fields = ("codigo", "articulo", "nombre")
    list_filter = ("cuadro_destino", "activo")


@admin.register(Feriado)
class FeriadoAdmin(admin.ModelAdmin):
    list_display = ("fecha", "descripcion", "tipo")
    list_filter = ("tipo",)


@admin.register(NovedadAsistencia)
class NovedadAsistenciaAdmin(admin.ModelAdmin):
    list_display = ("fecha", "agente", "estado", "formulario_numero", "suplente")
    search_fields = ("agente__apellido", "agente__dni", "formulario_numero")
    list_filter = ("estado",)


@admin.register(Disposicion)
class DisposicionAdmin(admin.ModelAdmin):
    list_display = ("numero_formateado", "anio", "numero", "fecha_emision")


@admin.register(RenglonMensual)
class RenglonMensualAdmin(admin.ModelAdmin):
    list_display = ("anio", "mes", "cuadro", "agente", "materia_nombre", "codigo_licencia")
    list_filter = ("anio", "mes", "cuadro")


@admin.register(Auditoria)
class AuditoriaAdmin(admin.ModelAdmin):
    """Solo lectura: la bitácora no se agrega, edita ni borra desde el admin."""
    list_display = ("timestamp", "usuario_nombre", "accion", "ip")
    search_fields = ("usuario_nombre", "accion", "detalles")
    list_filter = ("accion",)
    readonly_fields = ("usuario", "usuario_nombre", "accion", "detalles", "ip", "timestamp")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
