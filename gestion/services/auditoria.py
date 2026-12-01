"""Registro de auditoría inmutable (RF-20)."""
from ..models import Auditoria


def registrar_auditoria(usuario, accion, detalles="", ip=None, **kwargs):
    if not detalles and "detalle" in kwargs:
        detalles = kwargs["detalle"]
    nombre = usuario.username if (usuario and hasattr(usuario, "username") and usuario.is_authenticated) else "Sistema / Anónimo"
    Auditoria.objects.create(
        usuario=usuario if (usuario and hasattr(usuario, "is_authenticated") and usuario.is_authenticated) else None,
        usuario_nombre=nombre,
        accion=accion,
        detalles=detalles,
        ip=ip
    )
