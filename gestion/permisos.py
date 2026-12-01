"""Control de acceso por rol (RF-19).

Roles institucionales (grupos de Django):
    - Bedelía:        registro diario de asistencia, recepción de formularios,
                      suplencias y consultas.
    - Secretaría:     todo lo de Bedelía + legajos, carreras, cátedras,
                      procesamiento mensual, importación y auditoría.
    - Administración: superusuario; además gestiona usuarios (/admin/).

La matriz de la sección «MATRIZ» es la ÚNICA fuente de verdad: ninguna vista
decide roles por su cuenta.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

GRUPO_BEDELIA = "Bedelía"
GRUPO_SECRETARIA = "Secretaría"
GRUPO_ADMIN = "Administración"

# --------------------------------------------------------------------- MATRIZ
ROLES_OPERATIVOS = (GRUPO_BEDELIA, GRUPO_SECRETARIA, GRUPO_ADMIN)   # uso diario
ROLES_GESTION = (GRUPO_SECRETARIA, GRUPO_ADMIN)                     # altas, bajas, mensual, CSV
ROLES_AUDITORIA = (GRUPO_SECRETARIA, GRUPO_ADMIN)                   # consulta de bitácora
ROLES_ADMIN = (GRUPO_ADMIN,)                                        # usuarios y roles (RF-19)
# ----------------------------------------------------------------------------


def roles_de(user):
    """Conjunto de roles del usuario. El superusuario equivale a Administración."""
    if not getattr(user, "is_authenticated", False):
        return set()
    roles = set(user.groups.values_list("name", flat=True))
    if user.is_superuser:
        roles.add(GRUPO_ADMIN)
    return roles


def tiene_rol(user, *roles):
    return bool(roles_de(user) & set(roles))


def rol_requerido(*roles):
    """Exige sesión iniciada y pertenecer a alguno de ``roles``.
    Sin sesión redirige al login; con sesión pero sin rol responde 403."""
    def decorador(vista):
        @wraps(vista)
        @login_required
        def envoltura(request, *args, **kwargs):
            if not tiene_rol(request.user, *roles):
                raise PermissionDenied("Tu rol no tiene permiso para esta pantalla.")
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
