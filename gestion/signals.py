"""Auditoría de sesiones (P1-10 · RF-20): inicios, cierres e intentos fallidos."""
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .services import registrar_auditoria
from .utils import get_client_ip


@receiver(user_logged_in)
def auditar_login(sender, request, user, **kwargs):
    registrar_auditoria(user, "INICIO_SESION", "Inicio de sesión correcto.", ip=get_client_ip(request) if request else None)


@receiver(user_logged_out)
def auditar_logout(sender, request, user, **kwargs):
    registrar_auditoria(user, "CIERRE_SESION", "Cierre de sesión.", ip=get_client_ip(request) if request else None)


@receiver(user_login_failed)
def auditar_login_fallido(sender, credentials, request=None, **kwargs):
    # Nunca se guarda la contraseña; solo el usuario que se intentó usar.
    intento = str((credentials or {}).get("username", ""))[:100] or "(vacío)"
    registrar_auditoria(
        None, "LOGIN_FALLIDO", f"Intento de acceso fallido con el usuario '{intento}'.",
        ip=get_client_ip(request) if request else None,
    )
