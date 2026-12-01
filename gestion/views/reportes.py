"""Panel de inicio, alertas, calendario y consultas."""
from django.shortcuts import render, redirect
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from datetime import date, datetime
from ..models import Agente, Materia, Feriado, NovedadAsistencia, RenglonMensual, Auditoria
from ..permisos import rol_requerido, tiene_rol, ROLES_OPERATIVOS, ROLES_GESTION
from ..utils import parse_int, parse_id, parse_mes_anio, get_client_ip
from ..services import CalculadorAlertasService, registrar_auditoria


@rol_requerido(*ROLES_OPERATIVOS)
def dashboard_view(request):
    hoy = date.today()
    mes_actual = hoy.month
    anio_actual = hoy.year

    total_agentes = Agente.objects.filter(activo=True).count()
    asistencias_hoy = NovedadAsistencia.objects.filter(fecha=hoy)
    presentes_hoy = asistencias_hoy.filter(estado__in=["PR", "Presente"]).count()
    inasistencias_hoy = asistencias_hoy.filter(estado="I").count()
    licencias_hoy = asistencias_hoy.filter(estado__in=["LIC", "LT"]).count()

    novs_mes = NovedadAsistencia.objects.filter(fecha__year=anio_actual, fecha__month=mes_actual)
    total_inasistencias_mes = novs_mes.filter(estado="I").count()
    total_licencias_mes = novs_mes.filter(estado__in=["LIC", "LT"]).count()
    total_permisos_mes = novs_mes.filter(estado="P").count()

    renglones_mes = RenglonMensual.objects.filter(mes=mes_actual, anio=anio_actual)
    procesado_il01 = renglones_mes.filter(cuadro="IL-01").count()
    procesado_il02 = renglones_mes.filter(cuadro="IL-02").count()

    alertas_docentes = CalculadorAlertasService.obtener_alertas_docentes(anio_actual)
    alertas_criticas = [a for a in alertas_docentes if a["nivel"] in ["CRITICO", "ADVERTENCIA"]]

    ultimas_auditorias = Auditoria.objects.all()[:8]

    context = {
        "hoy": hoy,
        "mes_actual": mes_actual,
        "anio_actual": anio_actual,
        "total_agentes": total_agentes,
        "presentes_hoy": presentes_hoy,
        "inasistencias_hoy": inasistencias_hoy,
        "licencias_hoy": licencias_hoy,
        "total_inasistencias_mes": total_inasistencias_mes,
        "total_licencias_mes": total_licencias_mes,
        "total_permisos_mes": total_permisos_mes,
        "procesado_il01": procesado_il01,
        "procesado_il02": procesado_il02,
        "alertas_criticas": alertas_criticas[:5],
        "ultimas_auditorias": ultimas_auditorias,
    }
    return render(request, "gestion/dashboard.html", context)


@rol_requerido(*ROLES_OPERATIVOS)
def alertas_view(request):
    anio = parse_int(request.GET.get("anio"), default=date.today().year, minimo=2000, maximo=2100)

    alertas = CalculadorAlertasService.obtener_alertas_docentes(anio=anio)

    # Filtro opcional por nivel
    nivel_filtro = request.GET.get("nivel", "").upper()
    if nivel_filtro in ["CRITICO", "ADVERTENCIA", "NORMAL"]:
        alertas_filtradas = [a for a in alertas if a["nivel"] == nivel_filtro]
    else:
        alertas_filtradas = alertas

    # Conteo general
    total_docentes = len(alertas)
    total_criticos = sum(1 for a in alertas if a["nivel"] == "CRITICO")
    total_advertencia = sum(1 for a in alertas if a["nivel"] == "ADVERTENCIA")
    total_normal = sum(1 for a in alertas if a["nivel"] == "NORMAL")

    return render(request, "gestion/alertas.html", {
        "alertas": alertas_filtradas,
        "anio_sel": anio,
        "nivel_filtro": nivel_filtro,
        "total_docentes": total_docentes,
        "total_criticos": total_criticos,
        "total_advertencia": total_advertencia,
        "total_normal": total_normal,
    })


@rol_requerido(*ROLES_OPERATIVOS)
def calendario_view(request):
    hoy = date.today()
    mes, anio = parse_mes_anio(request, hoy)

    if mes < 1:
        mes = 12
        anio -= 1
    elif mes > 12:
        mes = 1
        anio += 1

    # Cálculo navegación de mes (siempre habilitada hacia adelante y atrás)
    if mes == 1:
        mes_anterior = 12
        anio_anterior = anio - 1
    else:
        mes_anterior = mes - 1
        anio_anterior = anio

    if mes == 12:
        mes_siguiente = 1
        anio_siguiente = anio + 1
    else:
        mes_siguiente = mes + 1
        anio_siguiente = anio

    # Alta opcional de feriado/día inhábil
    if request.method == "POST":
        if not tiene_rol(request.user, *ROLES_GESTION):
            raise PermissionDenied("Solo Secretaría o Administración pueden modificar el calendario.")
        fecha_str = request.POST.get("fecha")
        descripcion = request.POST.get("descripcion", "").strip()
        tipo = request.POST.get("tipo", "FERIADO")
        if fecha_str and descripcion:
            try:
                f_date = datetime.strptime(fecha_str, "%Y-%m-%d").date()
                feriado, created = Feriado.objects.update_or_create(
                    fecha=f_date,
                    defaults={"descripcion": descripcion, "tipo": tipo}
                )
                registrar_auditoria(
                    usuario=request.user,
                    accion="ALTA_FERIADO" if created else "MODIFICACION_FERIADO",
                    detalles=f"Registro en Calendario Escolar (RF-10): {f_date.strftime('%d/%m/%Y')} - {descripcion} ({tipo})",
                    ip=get_client_ip(request)
                )
                messages.success(request, f"Fecha {f_date.strftime('%d/%m/%Y')} registrada en el calendario escolar exitosamente.")
                return redirect(f"{request.path}?mes={f_date.month}&anio={f_date.year}")
            except Exception as e:
                messages.error(request, f"Error al registrar la fecha: {e}")

    feriados_mes = Feriado.objects.filter(fecha__year=anio, fecha__month=mes).order_by("fecha")
    feriados_anio = Feriado.objects.filter(fecha__year=anio).order_by("fecha")

    nombres_meses = [
        "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
        "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
    ]

    return render(request, "gestion/calendario.html", {
        "mes_sel": mes,
        "anio_sel": anio,
        "nombre_mes": nombres_meses[mes],
        "mes_anterior": mes_anterior,
        "anio_anterior": anio_anterior,
        "mes_siguiente": mes_siguiente,
        "anio_siguiente": anio_siguiente,
        "feriados_mes": feriados_mes,
        "feriados_anio": feriados_anio,
        "hoy": hoy,
    })


@rol_requerido(*ROLES_OPERATIVOS)
def consultas_view(request):
    anio_actual = date.today().year
    mes = parse_int(request.GET.get("mes"), minimo=1, maximo=12)
    agente_id = parse_id(request.GET.get("agente_id"))
    estado = request.GET.get("estado")
    materia_id = parse_id(request.GET.get("materia_id"))

    qs = NovedadAsistencia.objects.select_related("agente", "tipo_licencia", "suplente").all()

    if mes:
        qs = qs.filter(fecha__month=mes)
    if agente_id:
        qs = qs.filter(agente_id=agente_id)
    if estado:
        qs = qs.filter(estado=estado)
    if materia_id:
        qs = qs.filter(agente__designaciones__materia_id=materia_id).distinct()

    paginator = Paginator(qs, 25)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    alertas = CalculadorAlertasService.obtener_alertas_docentes(anio_actual)

    agentes_select = Agente.objects.filter(activo=True).order_by("apellido", "nombre")
    materias_select = Materia.objects.filter(activo=True).order_by("nombre")

    meses_choices = [
        ("1", "Enero"), ("2", "Febrero"), ("3", "Marzo"), ("4", "Abril"),
        ("5", "Mayo"), ("6", "Junio"), ("7", "Julio"), ("8", "Agosto"),
        ("9", "Septiembre"), ("10", "Octubre"), ("11", "Noviembre"), ("12", "Diciembre")
    ]

    context = {
        "page_obj": page_obj,
        "alertas": alertas,
        "agentes_select": agentes_select,
        "materias_select": materias_select,
        "meses_choices": meses_choices,
        "filtro_mes": str(mes) if mes else "",
        "filtro_agente": str(agente_id) if agente_id else "",
        "filtro_estado": estado,
        "filtro_materia": str(materia_id) if materia_id else "",
    }
    return render(request, "gestion/consultas.html", context)
