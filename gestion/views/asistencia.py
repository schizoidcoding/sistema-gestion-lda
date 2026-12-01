"""Asistencia diaria y recepción de formularios de justificación."""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse
from django.db import transaction
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from ..models import Agente, TipoLicencia, Feriado, NovedadAsistencia
from ..forms import RecepcionFormularioFisicoForm
from ..permisos import rol_requerido, ROLES_OPERATIVOS
from ..utils import parse_id, parse_fecha, get_client_ip
from ..services import JustificacionService, GrillaAsistenciaService, HorarioService, ids_con_catedra, registrar_auditoria, DIAS_MAP


@rol_requerido(*ROLES_OPERATIVOS)
def asistencia_diaria_view(request):
    fecha_sel = parse_fecha(request.GET.get("fecha") or request.POST.get("fecha"), default=date.today())
    es_fin_de_semana = fecha_sel.weekday() >= 5

    feriado_obj = Feriado.objects.filter(fecha=fecha_sel).first()

    if request.method == "POST":
        accion = request.POST.get("accion")
        agente_id = parse_id(request.POST.get("agente_id"))
        if agente_id is None:
            messages.error(request, "Solicitud inválida: falta o es incorrecto el docente seleccionado.")
            return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")
        agente = get_object_or_404(Agente, pk=agente_id)

        if es_fin_de_semana:
            msg_fds = "Sábados y domingos son días no laborales: no se registra asistencia."
            if request.headers.get("x-requested-with") == "XMLHttpRequest" or request.POST.get("ajax") == "1":
                return JsonResponse({"status": "error", "mensaje": msg_fds}, status=400)
            messages.error(request, msg_fds)
            return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

        if accion == "justificar_modal" or request.POST.get("formulario_numero"):
            form_num = request.POST.get("formulario_numero", "").strip()
            form_original = request.POST.get("formulario_original", "").strip()
            estado = request.POST.get("estado", "LIC")
            tipo_lic_id = request.POST.get("tipo_licencia_id")
            suplente_id = request.POST.get("suplente_id")
            fecha_desde_str = request.POST.get("fecha_desde")
            fecha_hasta_str = request.POST.get("fecha_hasta")
            fecha_desde_orig_str = request.POST.get("fecha_desde_original")
            fecha_hasta_orig_str = request.POST.get("fecha_hasta_original")
            obs = request.POST.get("observaciones", "").strip()
            adjunto = request.FILES.get("adjunto_certificado")

            try:
                fecha_d = datetime.strptime(fecha_desde_str, "%Y-%m-%d").date() if fecha_desde_str else fecha_sel
            except ValueError:
                fecha_d = fecha_sel

            try:
                fecha_h = datetime.strptime(fecha_hasta_str, "%Y-%m-%d").date() if fecha_hasta_str else fecha_d
            except ValueError:
                fecha_h = fecha_d

            fecha_d_orig = None
            if fecha_desde_orig_str:
                try:
                    fecha_d_orig = datetime.strptime(fecha_desde_orig_str, "%Y-%m-%d").date()
                except ValueError:
                    fecha_d_orig = None

            fecha_h_orig = None
            if fecha_hasta_orig_str:
                try:
                    fecha_h_orig = datetime.strptime(fecha_hasta_orig_str, "%Y-%m-%d").date()
                except ValueError:
                    fecha_h_orig = None

            if fecha_d > fecha_h:
                messages.error(request, "La fecha 'Desde' no puede ser posterior a la fecha 'Hasta'.")
                return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

            tipo_lic = TipoLicencia.objects.filter(pk=tipo_lic_id).first() if tipo_lic_id else None

            suplente = None
            if suplente_id:
                try:
                    suplente_id_int = int(suplente_id)
                    if suplente_id_int == agente.id:
                        messages.error(request, f"Incompatibilidad detectada: El docente titular {agente.nombre_completo} no puede seleccionarse como su propio suplente.")
                        return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")
                    suplente = Agente.objects.filter(pk=suplente_id_int).first()
                except ValueError:
                    suplente = None

            try:
                res_justif = JustificacionService.aplicar_justificacion(
                    agente=agente,
                    fecha_desde=fecha_d,
                    fecha_hasta=fecha_h,
                    formulario_numero=form_num,
                    estado=estado,
                    tipo_licencia=tipo_lic,
                    suplente=suplente,
                    observaciones=obs,
                    adjunto=adjunto,
                    usuario=request.user,
                    formulario_original=form_original,
                    fecha_desde_original=fecha_d_orig,
                    fecha_hasta_original=fecha_h_orig,
                    ip=get_client_ip(request)
                )
            except ValueError as ve:
                messages.error(request, str(ve))
                return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

            dias_proc = res_justif["dias_procesados"]
            dias_desv = res_justif["dias_desvinculados"]
            msg = f"¡Formulario {form_num} guardado con éxito para {agente.nombre_completo} ({dias_proc} día/s vigentes del {fecha_d.strftime('%d/%m/%Y')} al {fecha_h.strftime('%d/%m/%Y')})!"
            if dias_desv > 0:
                msg += f" Se desvincularon y restauraron a Inasistencia (I) {dias_desv} día/s fuera del nuevo rango."

            messages.success(request, msg)
            return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

        else:
            # Cambio de estado vía combo box o actualización de días (asociada a suplencia / lic. / permiso / LT)
            nuevo_estado = request.POST.get("estado", "PR")
            dias_param = request.POST.get("dias", "1")
            try:
                dias = max(1, min(365, int(dias_param)))
            except (ValueError, TypeError):
                dias = 1

            if nuevo_estado not in ["PR", "I", "P", "LIC", "LT"]:
                nuevo_estado = "PR"

            # Cambio 19: con licencia presentada (formulario cargado) no se puede marcar Presente
            # hasta que termine su período; para corregirla hay que editar el formulario.
            if nuevo_estado == "PR":
                nov_prev = NovedadAsistencia.objects.filter(agente=agente, fecha=fecha_sel).first()
                if nov_prev and nov_prev.estado in ("LIC", "LT") and nov_prev.formulario_numero:
                    msg_lic = (f"{agente.nombre_completo} tiene una licencia presentada (Form. {nov_prev.formulario_numero}) "
                               f"para esta fecha: no puede marcarse como Presente hasta que termine el período.")
                    if (request.headers.get("x-requested-with") == "XMLHttpRequest" or request.POST.get("ajax") == "1"
                            or "application/json" in request.headers.get("Accept", "")):
                        return JsonResponse({"status": "error", "mensaje": msg_lic}, status=400)
                    messages.error(request, msg_lic)
                    return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

            with transaction.atomic():
                if dias > 1 and nuevo_estado in ["LIC", "LT", "P", "I"]:
                    cur = fecha_sel
                    fecha_fin = fecha_sel + timedelta(days=dias - 1)
                    while cur <= fecha_fin:
                        nov, _ = NovedadAsistencia.objects.get_or_create(
                            agente=agente,
                            fecha=cur,
                            defaults={"estado": nuevo_estado, "registrado_por": request.user}
                        )
                        nov.estado = nuevo_estado
                        nov.registrado_por = request.user
                        nov.save()
                        cur += timedelta(days=1)

                    detalles_auditoria = (
                        f"Período de {dias} días ({fecha_sel.strftime('%d/%m/%Y')} al {fecha_fin.strftime('%d/%m/%Y')}) | "
                        f"Agente: {agente.nombre_completo} | Estado: {nuevo_estado}"
                    )
                else:
                    nov, _ = NovedadAsistencia.objects.get_or_create(
                        agente=agente,
                        fecha=fecha_sel,
                        defaults={"estado": nuevo_estado, "registrado_por": request.user}
                    )
                    nov.estado = nuevo_estado
                    if nuevo_estado == "PR":
                        nov.formulario_numero = None
                        nov.tipo_licencia = None
                        nov.suplente = None
                    nov.registrado_por = request.user
                    nov.save()
                    detalles_auditoria = (
                        f"Fecha: {fecha_sel.strftime('%d/%m/%Y')} | Agente: {agente.nombre_completo} | Estado: {nuevo_estado}"
                    )

                registrar_auditoria(
                    usuario=request.user,
                    accion="CAMBIO_ESTADO_ASISTENCIA",
                    detalles=detalles_auditoria,
                    ip=get_client_ip(request)
                )

            # Respuesta JSON para peticiones asíncronas (AJAX / Fetch)
            if (
                request.headers.get("x-requested-with") == "XMLHttpRequest"
                or request.POST.get("ajax") == "1"
                or "application/json" in request.headers.get("Accept", "")
            ):
                agentes_activos = Agente.objects.filter(activo=True).prefetch_related("designaciones", "designaciones__horarios")
                ids_vis = ids_con_catedra(agentes_activos, fecha_sel)
                agentes_activos = [ag for ag in agentes_activos if ag.id in ids_vis]
                novedades_dia = {
                    n.agente_id: n.estado 
                    for n in NovedadAsistencia.objects.filter(fecha=fecha_sel)
                }
                presentes = sum(
                    1 for ag in agentes_activos 
                    if novedades_dia.get(ag.id, "PR") in ["PR", "Presente"]
                )
                inasistencias = sum(
                    1 for ag in agentes_activos 
                    if novedades_dia.get(ag.id) == "I"
                )
                licencias = sum(
                    1 for ag in agentes_activos 
                    if novedades_dia.get(ag.id) in ["LIC", "LT"]
                )
                permisos = sum(
                    1 for ag in agentes_activos 
                    if novedades_dia.get(ag.id) == "P"
                )

                estado_dict = {
                    "PR": "Presente (PR)",
                    "I": "Inasistencia (I)",
                    "P": "Permiso (P)",
                    "LIC": "Lic. Médica (LIC)",
                    "LT": "Largo Tratamiento (LT)",
                }

                return JsonResponse({
                    "status": "ok",
                    "mensaje": f"Asistencia actualizada para {agente.nombre_completo}: {estado_dict.get(nuevo_estado, nuevo_estado)} ({dias} día/s).",
                    "agente_id": agente.id,
                    "estado": nuevo_estado,
                    "estado_display": estado_dict.get(nuevo_estado, nuevo_estado),
                    "dias": dias,
                    "resumen": {
                        "total_agentes": len(agentes_activos),
                        "presentes": presentes,
                        "inasistencias": inasistencias,
                        "licencias": licencias,
                        "permisos": permisos,
                        "licencias_permisos": licencias + permisos,
                    }
                })

            messages.success(
                request,
                f"Asistencia actualizada para {agente.nombre_completo}: {nuevo_estado} ({dias} día/s)."
            )
            return redirect(f"{request.path}?fecha={fecha_sel.strftime('%Y-%m-%d')}")

    nombre_dia = DIAS_MAP.get(fecha_sel.weekday(), "")
    agentes, filas, resumen_dia = GrillaAsistenciaService.construir(fecha_sel)
    tipos_licencia = TipoLicencia.objects.filter(activo=True).order_by("hoja", "articulo")
    suplentes_disponibles = agentes

    context = {
        "fecha_sel": fecha_sel,
        "nombre_dia": nombre_dia,
        "feriado_obj": feriado_obj,
        "es_fin_de_semana": es_fin_de_semana,
        "filas": filas,
        "resumen_dia": resumen_dia,
        "tipos_licencia": tipos_licencia,
        "suplentes_disponibles": suplentes_disponibles,
        "fecha_ayer": fecha_sel - timedelta(days=1),
        "fecha_manana": fecha_sel + timedelta(days=1),
    }
    return render(request, "gestion/asistencia_diaria.html", context)


@rol_requerido(*ROLES_OPERATIVOS)
def recepcion_formulario_view(request, agente_id, fecha):
    agente = get_object_or_404(Agente, pk=agente_id)
    fecha_obj = parse_fecha(fecha, default=date.today())

    catedras_hoy = [
        SimpleNamespace(materia=f["materia"], horas_catedra=f["horas_catedra"])
        for f in HorarioService.obtener_franjas_docente_en_fecha(agente, fecha_obj)
    ]

    nov = NovedadAsistencia.objects.filter(agente=agente, fecha=fecha_obj).first()

    if request.method == "POST":
        form = RecepcionFormularioFisicoForm(request.POST, request.FILES, titular_agente=agente)
        if form.is_valid():
            estado = form.cleaned_data["estado"]
            form_num = form.cleaned_data["formulario_numero"]
            tipo_lic = form.cleaned_data["tipo_licencia"]
            suplente = form.cleaned_data["suplente"]
            adjunto = form.cleaned_data.get("adjunto_certificado")
            obs = form.cleaned_data.get("observaciones")
            f_desde = form.cleaned_data.get("fecha_desde") or fecha_obj
            f_hasta = form.cleaned_data.get("fecha_hasta") or f_desde
            f_orig = form.cleaned_data.get("formulario_original") or (nov.formulario_numero if nov else None)

            try:
                JustificacionService.aplicar_justificacion(
                    agente=agente,
                    fecha_desde=f_desde,
                    fecha_hasta=f_hasta,
                    formulario_numero=form_num,
                    estado=estado,
                    tipo_licencia=tipo_lic,
                    suplente=suplente,
                    observaciones=obs,
                    adjunto=adjunto,
                    usuario=request.user,
                    formulario_original=f_orig,
                    ip=get_client_ip(request)
                )
            except ValueError as ve:
                messages.error(request, str(ve))
                return redirect(request.path)

            messages.success(request, f"¡Formulario físico {form_num} procesado con éxito para {agente.nombre_completo}!")
            return redirect(f"/asistencia/?fecha={fecha_obj.strftime('%Y-%m-%d')}")
    else:
        initial = {
            "estado": nov.estado if (nov and nov.estado in ["LIC", "P", "LT"]) else "LIC",
            "formulario_numero": nov.formulario_numero if nov else "",
            "tipo_licencia": nov.tipo_licencia if nov else None,
            "suplente": nov.suplente if nov else None,
            "observaciones": nov.observaciones if nov else ""
        }
        form = RecepcionFormularioFisicoForm(initial=initial, titular_agente=agente)

    context = {
        "agente": agente,
        "fecha": fecha_obj,
        "catedras_hoy": catedras_hoy,
        "form": form,
        "tiene_licencia_activa": (nov is not None and nov.estado in ["LIC", "LT"]),
        "licencia_activa_info": nov,
    }
    return render(request, "gestion/recepcion_formulario.html", context)
