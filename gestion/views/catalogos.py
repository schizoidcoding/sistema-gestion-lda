"""Carreras, espacios curriculares y nomenclador de licencias."""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.views.decorators.http import require_POST
from ..models import Carrera, Materia, TipoLicencia
from ..forms import CarreraForm, MateriaForm
from ..permisos import rol_requerido, ROLES_GESTION
from ..utils import get_client_ip
from ..services import registrar_auditoria


@rol_requerido(*ROLES_GESTION)
def carreras_list_view(request):
    carreras = Carrera.objects.all().prefetch_related("materias")
    return render(request, "gestion/carreras_list.html", {"carreras": carreras})


@rol_requerido(*ROLES_GESTION)
def carrera_create_view(request):
    if request.method == "POST":
        form = CarreraForm(request.POST)
        if form.is_valid():
            c = form.save()
            registrar_auditoria(
                usuario=request.user,
                accion="ALTA_CARRERA",
                detalles=f"Alta de carrera '{c.nombre}' (Código: {c.codigo}, Res: {c.resolucion or 'S/R'}) conforme a RF-05.",
                ip=get_client_ip(request)
            )
            messages.success(request, f"Carrera '{c.nombre}' creada exitosamente.")
            return redirect("carreras_list")
        else:
            messages.error(request, "Por favor corrija los errores indicados en el formulario de Carrera.")
    else:
        form = CarreraForm()
    return render(request, "gestion/carrera_form.html", {"form": form})


@rol_requerido(*ROLES_GESTION)
def carrera_edit_view(request, pk):
    carrera = get_object_or_404(Carrera, pk=pk)
    if request.method == "POST":
        form = CarreraForm(request.POST, instance=carrera)
        if form.is_valid():
            c = form.save()
            registrar_auditoria(
                usuario=request.user,
                accion="MODIFICACION_CARRERA",
                detalles=f"Modificación de carrera '{c.nombre}' (Código: {c.codigo}, Res: {c.resolucion or 'S/R'}) conforme a RF-05.",
                ip=get_client_ip(request)
            )
            messages.success(request, f"Carrera '{c.nombre}' actualizada exitosamente.")
            return redirect("carreras_list")
        else:
            messages.error(request, "Por favor corrija los errores indicados en el formulario de Carrera.")
    else:
        form = CarreraForm(instance=carrera)
    return render(request, "gestion/carrera_form.html", {"form": form, "carrera": carrera})


@rol_requerido(*ROLES_GESTION)
@require_POST
def carrera_baja_view(request, pk):
    carrera = get_object_or_404(Carrera, pk=pk)
    carrera.activo = False
    carrera.save()
    registrar_auditoria(
        usuario=request.user,
        accion="BAJA_LOGICA_CARRERA",
        detalles=f"Baja lógica de carrera '{carrera.nombre}' (Código: {carrera.codigo}) conforme a RF-05 y RN-03.",
        ip=get_client_ip(request)
    )
    messages.warning(request, f"Se ha registrado la baja lógica (pase a histórico) de la carrera '{carrera.nombre}'.")
    return redirect("carreras_list")


@rol_requerido(*ROLES_GESTION)
def materias_list_view(request):
    materias = Materia.objects.select_related("carrera").prefetch_related("carreras_adicionales").all()
    return render(request, "gestion/materias_list.html", {"materias": materias})


@rol_requerido(*ROLES_GESTION)
def materia_create_view(request):
    if request.method == "POST":
        form = MateriaForm(request.POST)
        if form.is_valid():
            m = form.save()
            otras = ", ".join(c.codigo for c in m.carreras_adicionales.all())
            registrar_auditoria(
                usuario=request.user,
                accion="ALTA_MATERIA",
                detalles=f"Alta del espacio curricular '{m.nombre}' (Código: {m.codigo}) en carrera '{m.carrera.nombre}'"
                         + (f" y también en: {otras}." if otras else "."),
                ip=get_client_ip(request)
            )
            messages.success(request, f"Materia {m.nombre} agregada.")
            return redirect("materias_list")
    else:
        form = MateriaForm()
    return render(request, "gestion/materia_form.html", {"form": form})


@rol_requerido(*ROLES_GESTION)
def materia_edit_view(request, pk):
    materia = get_object_or_404(Materia, pk=pk)
    if request.method == "POST":
        form = MateriaForm(request.POST, instance=materia)
        if form.is_valid():
            m = form.save()
            otras = ", ".join(c.codigo for c in m.carreras_adicionales.all())
            registrar_auditoria(
                usuario=request.user,
                accion="MODIFICACION_MATERIA",
                detalles=f"Modificación del espacio curricular '{m.nombre}' (Código: {m.codigo}) en carrera '{m.carrera.nombre}'"
                         + (f" y también en: {otras}." if otras else "."),
                ip=get_client_ip(request)
            )
            messages.success(request, f"Materia '{m.nombre}' actualizada exitosamente.")
            return redirect("materias_list")
        messages.error(request, "Por favor corrija los errores indicados en el formulario.")
    else:
        form = MateriaForm(instance=materia)
    return render(request, "gestion/materia_form.html", {"form": form, "materia": materia})


@rol_requerido(*ROLES_GESTION)
@require_POST
def materia_baja_view(request, pk):
    """Baja lógica / reactivación de un espacio curricular (RN-03). No se borra nunca."""
    materia = get_object_or_404(Materia, pk=pk)
    if materia.activo:
        activas = materia.designaciones.filter(activo=True).count()
        if activas:
            messages.error(
                request,
                f"No se puede dar de baja '{materia.nombre}': tiene {activas} designación(es) activa(s). "
                f"Primero dé de baja las designaciones."
            )
            return redirect("materias_list")
        materia.activo = False
        accion, texto = "BAJA_LOGICA_MATERIA", "dada de baja (pase a histórico)"
    else:
        materia.activo = True
        accion, texto = "REACTIVACION_MATERIA", "reactivada"
    materia.save()
    registrar_auditoria(
        usuario=request.user,
        accion=accion,
        detalles=f"Materia '{materia.nombre}' (Código: {materia.codigo}) {texto}.",
        ip=get_client_ip(request)
    )
    messages.success(request, f"Materia '{materia.nombre}' {texto}.")
    return redirect("materias_list")


@rol_requerido(*ROLES_GESTION)
def licencias_list_view(request):
    licencias = TipoLicencia.objects.all().order_by("hoja", "articulo")
    return render(request, "gestion/licencias_list.html", {"licencias": licencias})
