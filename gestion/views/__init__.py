"""Vistas de SIGET divididas por tema. Este paquete re-exporta cada vista para que
``urls.py`` siga usando ``views.nombre_de_vista``. Las vistas son finas: reciben el request,
llaman a ``services`` y devuelven la respuesta; los permisos se definen solo con ``@rol_requerido``."""
from .reportes import dashboard_view, alertas_view, calendario_view, consultas_view
from .asistencia import asistencia_diaria_view, recepcion_formulario_view
from .mensual import procesamiento_mensual_view, exportar_excel_mensual_view
from .agentes import agentes_list_view, agente_create_view, agente_edit_view, agente_detail_view
from .designaciones import designaciones_list_view, designacion_create_view, designacion_edit_view, designacion_detail_view, designacion_baja_view
from .suplencias import suplencia_create_view
from .catalogos import carreras_list_view, carrera_create_view, carrera_edit_view, carrera_baja_view, materias_list_view, materia_create_view, materia_edit_view, materia_baja_view, licencias_list_view
from .importacion import importar_csv_view

__all__ = [
    "dashboard_view",
    "alertas_view",
    "calendario_view",
    "consultas_view",
    "asistencia_diaria_view",
    "recepcion_formulario_view",
    "procesamiento_mensual_view",
    "exportar_excel_mensual_view",
    "agentes_list_view",
    "agente_create_view",
    "agente_edit_view",
    "agente_detail_view",
    "designaciones_list_view",
    "designacion_create_view",
    "designacion_edit_view",
    "designacion_detail_view",
    "designacion_baja_view",
    "suplencia_create_view",
    "carreras_list_view",
    "carrera_create_view",
    "carrera_edit_view",
    "carrera_baja_view",
    "materias_list_view",
    "materia_create_view",
    "materia_edit_view",
    "materia_baja_view",
    "licencias_list_view",
    "importar_csv_view",
]
