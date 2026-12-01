"""Vistas de sistema: usuarios y roles (RF-19), bitácora con filtros (RF-20),
nomenclador de licencias (alta/edición), parte diario en Excel y archivos
adjuntos protegidos.

Reglas: la seguridad real se aplica con @rol_requerido (permisos.py); las
acciones que modifican datos son solo por POST y quedan auditadas."""
import mimetypes
from datetime import date

from django.contrib import messages
from django.contrib.auth.models import User
from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils._os import safe_join
from django.views.decorators.http import require_POST

from .forms import (
    CargoForm, TipoLicenciaForm, UsuarioCrearForm, UsuarioEditarForm, UsuarioPasswordForm, aplicar_rol,
)
from .models import Auditoria, Cargo, TipoLicencia
from .permisos import (
    GRUPO_ADMIN, ROLES_ADMIN, ROLES_AUDITORIA, ROLES_GESTION, ROLES_OPERATIVOS, rol_requerido, roles_de,
)
from .services import ExportadorAsistenciaDiariaService, registrar_auditoria
from .utils import filtrar_sin_acentos, get_client_ip, parse_fecha, parse_id, parse_int


def _aud(request, accion, detalles):
    registrar_auditoria(request.user, accion, detalles, ip=get_client_ip(request))


# ===================================================================== MEDIA
@rol_requerido(*ROLES_OPERATIVOS)
def media_protegida(request, ruta):
    """Sirve certificados solo a usuarios con sesión y rol operativo (P1-6)."""
    try:
        destino = safe_join(settings.MEDIA_ROOT, ruta)
    except Exception:
        raise Http404("Archivo no encontrado.")
    import os
    if not os.path.isfile(destino):
        raise Http404("Archivo no encontrado.")
    tipo = mimetypes.guess_type(destino)[0] or "application/octet-stream"
    if tipo not in ("application/pdf", "image/jpeg", "image/png"):
        raise Http404("Tipo de archivo no permitido.")
    resp = FileResponse(open(destino, "rb"), content_type=tipo)
    resp["Content-Disposition"] = f'inline; filename="{os.path.basename(destino)}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp


# ================================================================== USUARIOS
def _otros_admins_activos(excluir_pk):
    return (
        User.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(groups__name=GRUPO_ADMIN))
        .exclude(pk=excluir_pk).distinct().count()
    )


@rol_requerido(*ROLES_ADMIN)
def usuarios_list_view(request):
    q = (request.GET.get("q") or "").strip()[:100]
    qs = User.objects.all().prefetch_related("groups").order_by("username")
    if q:
        qs = filtrar_sin_acentos(qs, q, ["username", "first_name", "last_name", "email"])
    page_obj = Paginator(qs, 25).get_page(parse_int(request.GET.get("page"), 1, 1))
    filas = [{"u": u, "roles": sorted(roles_de(u))} for u in page_obj]
    return render(request, "gestion/usuarios_list.html", {"page_obj": page_obj, "filas": filas, "q": q})


@rol_requerido(*ROLES_ADMIN)
def usuario_create_view(request):
    form = UsuarioCrearForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.save()
        _aud(request, "USUARIO_ALTA", f"Alta del usuario '{usuario.username}' con rol {form.cleaned_data['rol']}.")
        messages.success(request, f"Usuario {usuario.username} creado.")
        return redirect("usuarios_list")
    return render(request, "gestion/usuario_form.html", {"form": form, "titulo": "Nuevo usuario", "creando": True})


@rol_requerido(*ROLES_ADMIN)
def usuario_edit_view(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    form = UsuarioEditarForm(request.POST or None, instance=usuario)
    if request.method == "POST" and form.is_valid():
        nuevo_rol = form.cleaned_data["rol"]
        if usuario.pk == request.user.pk and (nuevo_rol != GRUPO_ADMIN or not form.cleaned_data["is_active"]):
            form.add_error(None, "No podés quitarte el rol de Administración ni desactivar tu propio usuario.")
        elif (nuevo_rol != GRUPO_ADMIN or not form.cleaned_data["is_active"]) and _otros_admins_activos(usuario.pk) == 0 \
                and GRUPO_ADMIN in roles_de(usuario):
            form.add_error(None, "Debe quedar al menos un usuario de Administración activo.")
        else:
            form.save()
            _aud(request, "USUARIO_EDICION", f"Edición del usuario '{usuario.username}' (rol {nuevo_rol}, activo={usuario.is_active}).")
            messages.success(request, f"Usuario {usuario.username} actualizado.")
            return redirect("usuarios_list")
    return render(request, "gestion/usuario_form.html", {"form": form, "titulo": f"Editar usuario: {usuario.username}",
                                                           "creando": False, "usuario_obj": usuario})


@rol_requerido(*ROLES_ADMIN)
def usuario_password_view(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    form = UsuarioPasswordForm(request.POST or None, usuario=usuario)
    if request.method == "POST" and form.is_valid():
        usuario.set_password(form.cleaned_data["password1"])
        usuario.save(update_fields=["password"])
        _aud(request, "USUARIO_CAMBIO_CLAVE", f"Cambio de contraseña del usuario '{usuario.username}'.")
        messages.success(request, f"Contraseña de {usuario.username} actualizada.")
        return redirect("usuarios_list")
    return render(request, "gestion/usuario_password.html", {"form": form, "usuario_obj": usuario})


@require_POST
@rol_requerido(*ROLES_ADMIN)
def usuario_baja_view(request, pk):
    """Baja lógica (desactivar/reactivar). Nunca se borra un usuario: la bitácora lo referencia."""
    usuario = get_object_or_404(User, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, "No podés desactivar tu propio usuario.")
    elif usuario.is_active and GRUPO_ADMIN in roles_de(usuario) and _otros_admins_activos(usuario.pk) == 0:
        messages.error(request, "Debe quedar al menos un usuario de Administración activo.")
    else:
        usuario.is_active = not usuario.is_active
        usuario.save(update_fields=["is_active"])
        accion = "USUARIO_REACTIVACION" if usuario.is_active else "USUARIO_BAJA"
        _aud(request, accion, f"Usuario '{usuario.username}': activo={usuario.is_active}.")
        messages.success(request, f"Usuario {usuario.username} {'reactivado' if usuario.is_active else 'dado de baja'}.")
    return redirect("usuarios_list")


# ================================================================= AUDITORÍA
@rol_requerido(*ROLES_AUDITORIA)
def auditoria_view(request):
    """Bitácora con filtros por texto, usuario, acción y rango de fechas (P1-10)."""
    q = (request.GET.get("q") or "").strip()[:100]
    usuario = (request.GET.get("usuario") or "").strip()[:100]
    accion = (request.GET.get("accion") or "").strip()[:100]
    desde = parse_fecha(request.GET.get("desde"))
    hasta = parse_fecha(request.GET.get("hasta"))

    qs = Auditoria.objects.all().order_by("-timestamp", "-id")
    if q:
        qs = filtrar_sin_acentos(qs, q, ["usuario_nombre", "accion", "detalles"])
    if usuario:
        qs = qs.filter(usuario_nombre=usuario)
    if accion:
        qs = qs.filter(accion=accion)
    if desde:
        qs = qs.filter(timestamp__date__gte=desde)
    if hasta:
        qs = qs.filter(timestamp__date__lte=hasta)

    page_obj = Paginator(qs, 50).get_page(parse_int(request.GET.get("page"), 1, 1))
    # Parámetros para conservar los filtros en la paginación
    partes = [f"{k}={v}" for k, v in (("q", q), ("usuario", usuario), ("accion", accion),
                                      ("desde", desde.isoformat() if desde else ""),
                                      ("hasta", hasta.isoformat() if hasta else "")) if v]
    from urllib.parse import quote
    qstring = "&".join(f"{p.split('=', 1)[0]}={quote(p.split('=', 1)[1])}" for p in partes)
    return render(request, "gestion/auditoria.html", {
        "page_obj": page_obj, "q": q, "f_usuario": usuario, "f_accion": accion,
        "f_desde": desde.isoformat() if desde else "", "f_hasta": hasta.isoformat() if hasta else "",
        "usuarios_opciones": Auditoria.objects.order_by().values_list("usuario_nombre", flat=True).distinct().order_by("usuario_nombre"),
        "acciones_opciones": Auditoria.objects.order_by().values_list("accion", flat=True).distinct().order_by("accion"),
        "qstring": qstring,
    })


# =============================================================== LICENCIAS
@rol_requerido(*ROLES_GESTION)
def licencia_create_view(request):
    form = TipoLicenciaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        lic = form.save()
        _aud(request, "LICENCIA_ALTA", f"Alta de artículo de licencia {lic.articulo} ({lic.codigo}) → {lic.cuadro_destino}.")
        messages.success(request, f"Licencia {lic.codigo} creada.")
        return redirect("licencias_list")
    return render(request, "gestion/licencia_form.html", {"form": form, "titulo": "Nuevo artículo de licencia"})


@rol_requerido(*ROLES_GESTION)
def licencia_edit_view(request, pk):
    lic = get_object_or_404(TipoLicencia, pk=pk)
    form = TipoLicenciaForm(request.POST or None, instance=lic)
    if request.method == "POST" and form.is_valid():
        form.save()
        _aud(request, "LICENCIA_EDICION", f"Edición de licencia {lic.articulo} ({lic.codigo}).")
        messages.success(request, f"Licencia {lic.codigo} actualizada.")
        return redirect("licencias_list")
    return render(request, "gestion/licencia_form.html", {"form": form, "titulo": f"Editar licencia {lic.codigo}", "licencia": lic})


@require_POST
@rol_requerido(*ROLES_GESTION)
def licencia_baja_view(request, pk):
    """Baja lógica / reactivación: las novedades y renglones históricos la referencian (RN-03)."""
    lic = get_object_or_404(TipoLicencia, pk=pk)
    lic.activo = not lic.activo
    lic.save(update_fields=["activo"])
    _aud(request, "LICENCIA_ACTIVACION" if lic.activo else "LICENCIA_BAJA", f"Licencia {lic.codigo}: activa={lic.activo}.")
    messages.success(request, f"Licencia {lic.codigo} {'reactivada' if lic.activo else 'dada de baja'}.")
    return redirect("licencias_list")


# ============================================================ PARTE DIARIO
@rol_requerido(*ROLES_OPERATIVOS)
def asistencia_diaria_excel_view(request):
    """Parte diario imprimible en Excel (solo docentes con cátedra ese día)."""
    fecha = parse_fecha(request.GET.get("fecha"), date.today())
    contenido = ExportadorAsistenciaDiariaService.generar(fecha).getvalue()
    _aud(request, "EXPORTAR_ASISTENCIA_DIARIA", f"Parte diario del {fecha.strftime('%d/%m/%Y')} exportado a Excel.")
    resp = HttpResponse(contenido, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="asistencia_{fecha.isoformat()}.xlsx"'
    return resp


# ==================================================================== CARGOS
@rol_requerido(*ROLES_GESTION)
def cargos_list_view(request):
    return render(request, "gestion/cargos_list.html", {"cargos": Cargo.objects.all()})


@rol_requerido(*ROLES_GESTION)
def cargo_create_view(request):
    form = CargoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cargo = form.save()
        _aud(request, "ALTA_CARGO", f"Alta del cargo '{cargo.nombre}' (código {cargo.codigo}, {cargo.categoria}).")
        messages.success(request, f"Cargo {cargo.nombre} creado.")
        return redirect("cargos_list")
    return render(request, "gestion/cargo_form.html", {"form": form, "titulo": "Nuevo cargo"})


@rol_requerido(*ROLES_GESTION)
def cargo_edit_view(request, pk):
    cargo = get_object_or_404(Cargo, pk=pk)
    form = CargoForm(request.POST or None, instance=cargo)
    if request.method == "POST" and form.is_valid():
        form.save()
        _aud(request, "EDICION_CARGO", f"Edición del cargo '{cargo.nombre}' (código {cargo.codigo}).")
        messages.success(request, f"Cargo {cargo.nombre} actualizado.")
        return redirect("cargos_list")
    return render(request, "gestion/cargo_form.html", {"form": form, "titulo": f"Editar cargo: {cargo.nombre}"})


@require_POST
@rol_requerido(*ROLES_GESTION)
def cargo_baja_view(request, pk):
    """Baja lógica / reactivación: las designaciones históricas lo referencian (RN-03)."""
    cargo = get_object_or_404(Cargo, pk=pk)
    cargo.activo = not cargo.activo
    cargo.save(update_fields=["activo"])
    _aud(request, "REACTIVACION_CARGO" if cargo.activo else "BAJA_CARGO", f"Cargo '{cargo.nombre}': activo={cargo.activo}.")
    messages.success(request, f"Cargo {cargo.nombre} {'reactivado' if cargo.activo else 'dado de baja'}.")
    return redirect("cargos_list")
