from django.conf import settings

from .permisos import (GRUPO_ADMIN, ROLES_AUDITORIA, ROLES_GESTION, roles_de)


def roles(request):
    """Banderas de rol para ocultar en el menú lo que el usuario no puede usar.
    (La seguridad real se aplica en cada vista con @rol_requerido.)"""
    actuales = roles_de(request.user)
    return {
        "puede_gestionar": bool(actuales & set(ROLES_GESTION)),
        "puede_auditar": bool(actuales & set(ROLES_AUDITORIA)),
        "es_administracion": GRUPO_ADMIN in actuales,
        # Las credenciales de demostración solo se muestran en desarrollo.
        "mostrar_demo": bool(settings.DEBUG),
    }
