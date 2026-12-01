"""Validadores compartidos de SIGET (P1-6 y P1-7).

- Certificados adjuntos: extensión, tamaño y firma de bytes; renombrado a UUID.
- Documentos de identidad: DNI numérico de 7 u 8 dígitos (RN-01), CUIL y teléfono.
"""
import os
import re
import uuid

from django.core.exceptions import ValidationError

# ------------------------------------------------------------------ DNI / CUIL
DNI_RE = re.compile(r"^\d{7,8}$")


def normalizar_dni(valor):
    """Quita puntos, espacios y guiones. Conserva los ceros a la izquierda."""
    return re.sub(r"[.\s-]", "", str(valor or ""))


def validar_dni(valor):
    """Devuelve el DNI normalizado o lanza ValidationError (solo 7 u 8 dígitos)."""
    dni = normalizar_dni(valor)
    if not dni:
        raise ValidationError("El DNI es obligatorio y no puede quedar vacío.")
    if not DNI_RE.match(dni):
        raise ValidationError("El DNI debe contener solo números (7 u 8 dígitos), sin letras ni símbolos (RN-01).")
    return dni


def validar_cuil(valor):
    """CUIL opcional: 11 dígitos, con o sin guiones. Devuelve '' si está vacío."""
    cuil = str(valor or "").strip()
    if not cuil:
        return ""
    digitos = re.sub(r"[-\s]", "", cuil)
    if not digitos.isdigit() or len(digitos) != 11:
        raise ValidationError("El CUIL debe tener 11 dígitos numéricos (ej: 20-12345678-9).")
    return f"{digitos[:2]}-{digitos[2:10]}-{digitos[10]}"


def validar_telefono(valor):
    """Teléfono opcional: dígitos, espacios, guiones, paréntesis y '+' (10 a 14 dígitos)."""
    tel = str(valor or "").strip()
    if not tel:
        return ""
    if not re.fullmatch(r"[\d\s\-()+]+", tel):
        raise ValidationError("El teléfono solo admite números, espacios, guiones, paréntesis y '+'.")
    if not (10 <= len(re.sub(r"\D", "", tel)) <= 14):
        raise ValidationError("El teléfono debe tener entre 10 y 14 dígitos (ej: 3624-123456).")
    return tel


# ---------------------------------------------------------------- Certificados
EXTENSIONES_CERTIFICADO = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_BYTES_CERTIFICADO = 5 * 1024 * 1024  # 5 MB

# Firmas ("magic numbers") de cada formato permitido.
_FIRMAS = {
    ".pdf": (b"%PDF-",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


def validar_certificado(archivo):
    """Valida un certificado adjunto y lo renombra a un UUID.

    Exige extensión .pdf/.jpg/.jpeg/.png, hasta 5 MB y que los primeros bytes
    coincidan con el formato declarado (un ``virus.exe`` renombrado a ``.pdf``
    se rechaza). Devuelve el mismo objeto de archivo con ``name`` ya
    saneado (UUID + extensión), listo para guardarse.
    Lanza ``ValidationError`` si no cumple."""
    if not archivo:
        return archivo
    nombre = os.path.basename(getattr(archivo, "name", "") or "")
    ext = os.path.splitext(nombre)[1].lower()
    if ext not in EXTENSIONES_CERTIFICADO:
        raise ValidationError(
            f"Archivo no permitido ('{ext or 'sin extensión'}'). Solo se admiten PDF, JPG o PNG."
        )
    tam = getattr(archivo, "size", None)
    if tam is None or tam <= 0:
        raise ValidationError("El archivo adjunto está vacío.")
    if tam > MAX_BYTES_CERTIFICADO:
        raise ValidationError(
            f"El archivo supera el máximo de {MAX_BYTES_CERTIFICADO // (1024 * 1024)} MB "
            f"(tamaño actual: {tam / (1024 * 1024):.1f} MB)."
        )
    try:
        archivo.seek(0)
        cabecera = archivo.read(16)
        archivo.seek(0)
    except Exception:
        raise ValidationError("No se pudo leer el archivo adjunto.")
    if not any(cabecera.startswith(f) for f in _FIRMAS[ext]):
        raise ValidationError("El contenido del archivo no coincide con su extensión; fue rechazado.")
    archivo.name = f"{uuid.uuid4().hex}{'.jpg' if ext == '.jpeg' else ext}"
    return archivo
