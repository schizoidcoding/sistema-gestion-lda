"""Utilidades compartidas por las vistas de SIGET.

Todas las funciones de lectura de parámetros son *tolerantes*: ante un valor
inválido devuelven el valor por defecto en lugar de lanzar una excepción, para
que ninguna URL con parámetros manipulados produzca un error 500.
"""
import ipaddress
from datetime import date, datetime

ANIO_MIN = 2000
ANIO_MAX = 2100


def parse_int(valor, default=None, minimo=None, maximo=None):
    """Convierte ``valor`` a int. Devuelve ``default`` si no es un entero válido
    o si queda fuera del rango [minimo, maximo]."""
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        return default
    if minimo is not None and numero < minimo:
        return default
    if maximo is not None and numero > maximo:
        return default
    return numero


ID_MAX = 2_147_483_647  # límite de un INTEGER de 32 bits (SQLite/MySQL)


def parse_id(valor):
    """Identificador numérico positivo y acotado, o None. Evita errores de
    conversión y de desbordamiento (OverflowError) al filtrar por pk."""
    return parse_int(valor, default=None, minimo=1, maximo=ID_MAX)


def parse_fecha(valor, default=None):
    """Convierte 'AAAA-MM-DD' a date. Devuelve ``default`` si es inválida
    (por ejemplo '2026-02-30' o texto libre)."""
    try:
        return datetime.strptime(str(valor).strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return default


def parse_mes_anio(request, hoy=None):
    """Lee ``mes`` y ``anio`` de GET (o POST) con validación de rango.

    Devuelve (mes, anio) con mes en 1..12 y anio en 2000..2100; cualquier
    valor ausente o inválido se reemplaza por el mes/año actual."""
    hoy = hoy or date.today()
    datos = request.GET if request.GET.get("mes") or request.GET.get("anio") else request.POST
    mes = parse_int(datos.get("mes"), default=hoy.month, minimo=1, maximo=12)
    anio = parse_int(datos.get("anio"), default=hoy.year, minimo=ANIO_MIN, maximo=ANIO_MAX)
    return mes, anio


def get_client_ip(request):
    """IP del cliente para la bitácora de auditoría.

    Por defecto usa REMOTE_ADDR (no falsificable por el cliente). Solo si el
    despliegue está detrás de un proxy de confianza se activa
    ``TRUST_X_FORWARDED_FOR = True`` en settings para leer X-Forwarded-For."""
    from django.conf import settings
    candidata = request.META.get("REMOTE_ADDR")
    if getattr(settings, "TRUST_X_FORWARDED_FOR", False):
        reenviada = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
        if reenviada:
            candidata = reenviada
    try:
        return str(ipaddress.ip_address(candidata)) if candidata else None
    except ValueError:
        return None
