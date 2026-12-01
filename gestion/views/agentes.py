"""Catálogo de agentes (alta, edición, ficha)."""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.core.paginator import Paginator
from django.utils import timezone
from datetime import date
from calendar import monthrange
from ..models import Agente
from ..forms import AgenteForm
from ..permisos import rol_requerido, ROLES_OPERATIVOS, ROLES_GESTION
from ..utils import parse_mes_anio, get_client_ip, filtrar_sin_acentos
from ..services import CalculadorAlertasService, CoberturaLicenciaService, registrar_auditoria


@rol_requerido(*ROLES_OPERATIVOS)
def agentes_list_view(request):
    q = request.GET.get("q", "").strip()
    qs = Agente.objects.all().prefetch_related("designaciones")
    if q:
        qs = filtrar_sin_acentos(qs, q, ["apellido", "nombre", "dni", "legajo"])

    paginator = Paginator(qs, 15)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    return render(request, "gestion/agentes_list.html", {"page_obj": page_obj, "q": q})


@rol_requerido(*ROLES_GESTION)
def agente_create_view(request):
    if request.method == "POST":
        form = AgenteForm(request.POST)
        if form.is_valid():
            agente = form.save()
            registrar_auditoria(
                usuario=request.user,
                accion="ALTA_AGENTE",
                detalles=f"Alta del agente {agente.nombre_completo} (DNI: {agente.dni}).",
                ip=get_client_ip(request)
            )
            messages.success(request, f"Docente {agente.nombre_completo} registrado con éxito en el padrón institucional.")
            return redirect("agentes_list")
        else:
            messages.error(request, "No se pudo registrar el docente. Revise los errores señalados en el formulario.")
    else:
        form = AgenteForm()
    return render(request, "gestion/agente_form.html", {"form": form, "titulo": "Registrar Nuevo Agente Docente"})


@rol_requerido(*ROLES_GESTION)
def agente_edit_view(request, pk):
    agente = get_object_or_404(Agente, pk=pk)
    if request.method == "POST":
        form = AgenteForm(request.POST, instance=agente)
        if form.is_valid():
            agente = form.save()
            estado_txt = "activo en planta" if agente.activo else "en estado histórico / baja lógica (RN-03)"
            registrar_auditoria(
                usuario=request.user,
                accion="MODIFICACION_AGENTE",
                detalles=f"Modificación del agente {agente.nombre_completo} (DNI: {agente.dni}, Estado: {estado_txt}).",
                ip=get_client_ip(request)
            )
            if agente.activo:
                messages.success(request, f"Docente {agente.nombre_completo} actualizado correctamente (Activo en planta institucional).")
            else:
                messages.warning(request, f"Docente {agente.nombre_completo} actualizado y pasado a archivo histórico (Baja lógica RN-03).")
            return redirect("agentes_list")
        else:
            messages.error(request, "No se pudieron guardar los cambios. Revise los errores señalados en el formulario.")
    else:
        form = AgenteForm(instance=agente)
    return render(request, "gestion/agente_form.html", {"form": form, "titulo": f"Modificar Agente: {agente.nombre_completo}"})


@rol_requerido(*ROLES_OPERATIVOS)
def agente_detail_view(request, pk):
    agente = get_object_or_404(Agente, pk=pk)
    designaciones = agente.designaciones.filter(activo=True).select_related("materia", "materia__carrera").prefetch_related("horarios")
    designaciones_hist = agente.designaciones.filter(activo=False).select_related("materia", "materia__carrera").prefetch_related("horarios")

    hoy = timezone.localdate() if hasattr(timezone, "localdate") else date.today()

    # 1. Selector de período: Mes y Año (por defecto mes y año actual)
    mes_sel, anio_sel = parse_mes_anio(request, hoy)

    _, ultimo_dia = monthrange(anio_sel, mes_sel)
    fecha_inicio_mes = date(anio_sel, mes_sel, 1)
    fecha_fin_mes = date(anio_sel, mes_sel, ultimo_dia)

    # 2. Tabla de novedades del período (orden cronológico)
    # Conserva intactos todos los registros históricos y justificaciones originales (RF-14)
    novedades_mes = agente.novedades_asistencia.filter(
        fecha__gte=fecha_inicio_mes,
        fecha__lte=fecha_fin_mes
    ).select_related("tipo_licencia", "suplente").order_by("fecha")

    resumen_mes = {
        "total": novedades_mes.count(),
        "presentes": novedades_mes.filter(estado__in=["PR", "Presente"]).count(),
        "inasistencias": novedades_mes.filter(estado="I").count(),
        "licencias": novedades_mes.filter(estado__in=["LIC", "LT"]).count(),
        "permisos": novedades_mes.filter(estado="P").count(),
        "licencias_permisos": novedades_mes.filter(estado__in=["LIC", "LT", "P"]).count(),
    }

    # 3. Resumen Anual Independiente (RF-18)
    # Calculado sobre todo el año anio_sel sin ser afectado por el filtro de mes
    resumen_anual = CalculadorAlertasService.obtener_resumen_docente_anual(agente, anio_sel)

    meses_choices = [
        (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"),
        (5, "Mayo"), (6, "Junio"), (7, "Julio"), (8, "Agosto"),
        (9, "Septiembre"), (10, "Octubre"), (11, "Noviembre"), (12, "Diciembre")
    ]
    nombre_mes_sel = dict(meses_choices).get(mes_sel, "")

    anios_disponibles = sorted(set([hoy.year - 1, hoy.year, hoy.year + 1, anio_sel]), reverse=True)

    return render(request, "gestion/agente_detail.html", {
        "agente": agente,
        "designaciones": designaciones,
        "designaciones_hist": designaciones_hist,
        "cobertura_licencia": CoberturaLicenciaService.por_agentes([agente.pk]).get(agente.pk),
        "novedades_mes": novedades_mes,
        "resumen_mes": resumen_mes,
        "resumen_anual": resumen_anual,
        "mes_sel": mes_sel,
        "anio_sel": anio_sel,
        "nombre_mes_sel": nombre_mes_sel,
        "meses_choices": meses_choices,
        "anios_disponibles": anios_disponibles,
        "hoy": hoy,
    })
