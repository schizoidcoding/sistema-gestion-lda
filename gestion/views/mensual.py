"""Procesamiento mensual y exportación IL-01 / IL-02."""
from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import HttpResponse
from ..models import RenglonMensual
from ..permisos import rol_requerido, ROLES_GESTION
from ..utils import parse_mes_anio, get_client_ip
from ..services import ProcesadorMensualService, ExportadorExcelService, registrar_auditoria


@rol_requerido(*ROLES_GESTION)
def procesamiento_mensual_view(request):
    mes_sel, anio_sel = parse_mes_anio(request)

    if request.method == "POST":
        res = ProcesadorMensualService.procesar_mes(mes=mes_sel, anio=anio_sel, usuario_responsable=request.user)
        if res["success"]:
            messages.success(request, res["mensaje"])
        else:
            messages.error(request, res["mensaje"])
        return redirect(f"{request.path}?mes={mes_sel}&anio={anio_sel}")

    renglones_il01 = RenglonMensual.objects.filter(
        mes=mes_sel, anio=anio_sel, cuadro="IL-01"
    ).select_related("agente", "tipo_licencia", "disposicion", "suplente").order_by("agente__apellido", "agente__nombre", "desde")

    renglones_il02 = RenglonMensual.objects.filter(
        mes=mes_sel, anio=anio_sel, cuadro="IL-02"
    ).select_related("agente", "tipo_licencia", "disposicion", "suplente").order_by("agente__apellido", "agente__nombre", "desde")

    total_renglones = renglones_il01.count() + renglones_il02.count()
    total_horas_il01 = sum(r.horas_afectadas for r in renglones_il01)
    total_horas_il02 = sum(r.horas_afectadas for r in renglones_il02)

    meses_choices = [
        (1, "Enero"), (2, "Febrero"), (3, "Marzo"), (4, "Abril"),
        (5, "Mayo"), (6, "Junio"), (7, "Julio"), (8, "Agosto"),
        (9, "Septiembre"), (10, "Octubre"), (11, "Noviembre"), (12, "Diciembre")
    ]

    context = {
        "mes_sel": mes_sel,
        "anio_sel": anio_sel,
        "meses_choices": meses_choices,
        "renglones_il01": renglones_il01,
        "renglones_il02": renglones_il02,
        "total_renglones": total_renglones,
        "total_horas_il01": total_horas_il01,
        "total_horas_il02": total_horas_il02,
    }
    return render(request, "gestion/procesamiento_mensual.html", context)


@rol_requerido(*ROLES_GESTION)
def exportar_excel_mensual_view(request):
    mes, anio = parse_mes_anio(request)

    buffer = ExportadorExcelService.generar_reporte_mensual(mes=mes, anio=anio)
    filename = f"Planilla_Estadistica_Oficial_{anio}_{mes:02d}.xlsx"

    registrar_auditoria(
        usuario=request.user,
        accion="EXPORTACION_EXCEL_OFICIAL",
        detalles=f"Descarga de planilla mensual oficial período {mes:02d}/{anio}.",
        ip=get_client_ip(request)
    )

    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
