"""Capa de servicios de SIGET: lógica de negocio sin dependencia del request.

Se divide por tema; este paquete re-exporta los nombres públicos para que
``from gestion.services import X`` siga funcionando (views, signals, tests).
Dirección de dependencias: models <- services <- views."""
from .constantes import DIAS_MAP
from .auditoria import registrar_auditoria
from .horarios import HorarioService, DIAS_SEMANA_ORDEN
from .mensual import ProcesadorMensualService
from .exportacion import ExportadorExcelService, ExportadorAsistenciaDiariaService
from .importacion import ImportadorCSVService
from .alertas import CalculadorAlertasService
from .asistencia import JustificacionService, CoberturaLicenciaService, GrillaAsistenciaService, ids_con_catedra

__all__ = [
    "DIAS_MAP", "registrar_auditoria", "HorarioService", "DIAS_SEMANA_ORDEN",
    "ProcesadorMensualService", "ExportadorExcelService", "ExportadorAsistenciaDiariaService",
    "ImportadorCSVService", "CalculadorAlertasService", "JustificacionService", "CoberturaLicenciaService", "GrillaAsistenciaService", "ids_con_catedra",
]
