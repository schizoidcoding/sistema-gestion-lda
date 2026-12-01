"""Formularios de SIGET divididos por tema; se re-exportan para que ``from gestion.forms import X`` siga funcionando."""
from .designaciones import DIAS_HABILES, DIAS_HABILES_NOMBRES, DesignacionForm, HorarioDesignacionForm, BaseHorarioFormSet, HorarioFormSet, SuplenciaForm, AsignarSuplenciaForm
from .personal import AgenteForm
from .catalogos import CarreraForm, MateriaForm, TipoLicenciaForm, CargoForm
from .asistencia import RecepcionFormularioFisicoForm
from .importacion import ImportarCSVForm
from .usuarios import ROL_CHOICES, aplicar_rol, UsuarioBaseForm, UsuarioCrearForm, UsuarioEditarForm, UsuarioPasswordForm

__all__ = [
    "DIAS_HABILES",
    "DIAS_HABILES_NOMBRES",
    "DesignacionForm",
    "HorarioDesignacionForm",
    "BaseHorarioFormSet",
    "HorarioFormSet",
    "SuplenciaForm",
    "AsignarSuplenciaForm",
    "AgenteForm",
    "CarreraForm",
    "MateriaForm",
    "TipoLicenciaForm",
    "CargoForm",
    "RecepcionFormularioFisicoForm",
    "ImportarCSVForm",
    "ROL_CHOICES",
    "aplicar_rol",
    "UsuarioBaseForm",
    "UsuarioCrearForm",
    "UsuarioEditarForm",
    "UsuarioPasswordForm",
]
