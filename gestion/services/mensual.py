"""Procesamiento mensual: renglones IL-01 / IL-02 y disposiciones (RN-07, RN-10, RN-11)."""
from datetime import date
from django.db import transaction
from ..models import TipoLicencia, NovedadAsistencia, Disposicion, RenglonMensual, DEFAULT_OFFICE_CODE
from .horarios import HorarioService
from .auditoria import registrar_auditoria


class ProcesadorMensualService:
    @classmethod
    @transaction.atomic
    def procesar_mes(cls, mes: int, anio: int, usuario_responsable=None) -> dict:
        RenglonMensual.objects.filter(mes=mes, anio=anio).delete()
        # Limpieza de disposiciones previas huérfanas sin renglones para evitar saltos correlativos (RF-16)
        Disposicion.objects.filter(anio=anio, renglones__isnull=True).delete()

        novedades = NovedadAsistencia.objects.filter(
            fecha__year=anio,
            fecha__month=mes,
            estado__in=["I", "LIC", "P", "LT"]
        ).select_related("agente", "tipo_licencia", "suplente").order_by(
            "agente__apellido", "agente__nombre", "fecha"
        )

        if not novedades.exists():
            return {
                "success": True,
                "total_renglones": 0,
                "il01_count": 0,
                "il02_count": 0,
                "disposiciones_creadas": 0,
                "mensaje": f"No se registraron inasistencias ni licencias (I, LIC, P, LT) para el período {mes:02d}/{anio}."
            }

        tipo_lic_defecto_i = TipoLicencia.objects.filter(codigo="I").first()
        tipo_lic_defecto_p = TipoLicencia.objects.filter(codigo="115").first()
        tipo_lic_defecto_lic = TipoLicencia.objects.filter(codigo="114A").first()

        novedades_por_agente = {}
        for nov in novedades:
            agente_id = nov.agente_id
            if agente_id not in novedades_por_agente:
                novedades_por_agente[agente_id] = []
            novedades_por_agente[agente_id].append(nov)

        agentes_ordenados = sorted(
            novedades_por_agente.keys(),
            key=lambda a_id: (
                novedades_por_agente[a_id][0].agente.apellido.lower(),
                novedades_por_agente[a_id][0].agente.nombre.lower()
            )
        )

        ultima_disp = Disposicion.objects.filter(anio=anio).order_by("-numero").first()
        proximo_numero_disp = (ultima_disp.numero + 1) if ultima_disp else 1

        renglones_creados = []
        disposiciones_nuevas = 0

        for agente_id in agentes_ordenados:
            lista_novs = novedades_por_agente[agente_id]
            
            bloques = []
            bloque_actual = []
            for nov in lista_novs:
                if not bloque_actual:
                    bloque_actual.append(nov)
                else:
                    ultimo = bloque_actual[-1]
                    es_consecutivo = (nov.fecha - ultimo.fecha).days == 1
                    # Si comparten número de formulario físico no vacío, pertenecen al mismo bloque de justificación (RN-11)
                    mismo_form = bool(
                        nov.formulario_numero and ultimo.formulario_numero and
                        nov.formulario_numero.strip().upper() == ultimo.formulario_numero.strip().upper()
                    )
                    mismo_tipo = (nov.estado == ultimo.estado and nov.formulario_numero == ultimo.formulario_numero)
                    if (es_consecutivo and mismo_tipo) or (mismo_form and nov.estado == ultimo.estado):
                        bloque_actual.append(nov)
                    else:
                        bloques.append(bloque_actual)
                        bloque_actual = [nov]
            if bloque_actual:
                bloques.append(bloque_actual)

            for bloque in bloques:
                fecha_desde = bloque[0].fecha
                fecha_hasta = bloque[-1].fecha
                primer_nov = bloque[0]

                tipo_lic = primer_nov.tipo_licencia
                if not tipo_lic:
                    if primer_nov.estado == "I":
                        tipo_lic = tipo_lic_defecto_i
                    elif primer_nov.estado == "P":
                        tipo_lic = tipo_lic_defecto_p
                    else:
                        tipo_lic = tipo_lic_defecto_lic

                cuadro_destino = "IL-01" if (tipo_lic and tipo_lic.cuadro_destino == "IL-01") else "IL-02"
                articulo_str = tipo_lic.articulo if tipo_lic else "Inasistencia"
                codigo_str = tipo_lic.codigo if tipo_lic else primer_nov.estado

                num_disp = proximo_numero_disp
                disp_str = f"Disp. N° {num_disp:03d}/{anio}"
                disposicion_obj, created = Disposicion.objects.get_or_create(
                    anio=anio,
                    numero=num_disp,
                    defaults={
                        "numero_formateado": disp_str,
                        "fecha_emision": date.today(),
                        "observaciones": f"Asignada a {primer_nov.agente.nombre_completo} para el período {fecha_desde} al {fecha_hasta}."
                    }
                )
                if created:
                    proximo_numero_disp += 1
                    disposiciones_nuevas += 1

                fechas_del_bloque = [n.fecha for n in bloque]
                agente_obj = primer_nov.agente
                designaciones_agente = list(agente_obj.designaciones.filter(activo=True).select_related("materia", "materia__carrera"))

                materias_impactadas = False
                for fecha_dia in fechas_del_bloque:
                    franjas_del_dia = HorarioService.obtener_franjas_docente_en_fecha(agente_obj, fecha_dia)

                    for franja in franjas_del_dia:
                        materias_impactadas = True
                        desig = franja["designacion"]
                        suplente_final = primer_nov.suplente
                        if suplente_final:
                            obs = f"Reemplazado por: {suplente_final.apellido}, {suplente_final.nombre}"
                        else:
                            obs = "Sin suplente asignado / Cátedra sin cobertura"

                        renglon = RenglonMensual(
                            mes=mes,
                            anio=anio,
                            cuadro=cuadro_destino,
                            oficina=DEFAULT_OFFICE_CODE,
                            agente=agente_obj,
                            designacion=desig,
                            materia_nombre=desig.materia.nombre,
                            carrera_nombre=desig.materia.carrera.nombre,
                            situacion_revista=desig.situacion_revista,
                            horas_afectadas=franja["horas_catedra"],
                            desde=fecha_desde,
                            hasta=fecha_hasta,
                            tipo_licencia=tipo_lic,
                            articulo=articulo_str,
                            codigo_licencia=codigo_str,
                            disposicion=disposicion_obj,
                            formulario_numero=primer_nov.formulario_numero,
                            suplente=suplente_final,
                            observaciones=obs,
                            creado_por=usuario_responsable
                        )
                        renglones_creados.append(renglon)

                if not materias_impactadas:
                    desig_generica = designaciones_agente[0] if designaciones_agente else None
                    if desig_generica:
                        renglon = RenglonMensual(
                            mes=mes,
                            anio=anio,
                            cuadro=cuadro_destino,
                            oficina=DEFAULT_OFFICE_CODE,
                            agente=agente_obj,
                            designacion=desig_generica,
                            materia_nombre=desig_generica.materia.nombre,
                            carrera_nombre=desig_generica.materia.carrera.nombre,
                            situacion_revista=desig_generica.situacion_revista,
                            horas_afectadas=desig_generica.horas_catedra,
                            desde=fecha_desde,
                            hasta=fecha_hasta,
                            tipo_licencia=tipo_lic,
                            articulo=articulo_str,
                            codigo_licencia=codigo_str,
                            disposicion=disposicion_obj,
                            formulario_numero=primer_nov.formulario_numero,
                            suplente=primer_nov.suplente,
                            observaciones="Jornada institucional sin cátedra directa",
                            creado_por=usuario_responsable
                        )
                        renglones_creados.append(renglon)

        RenglonMensual.objects.bulk_create(renglones_creados)

        il01_total = sum(1 for r in renglones_creados if r.cuadro == "IL-01")
        il02_total = sum(1 for r in renglones_creados if r.cuadro == "IL-02")

        registrar_auditoria(
            usuario=usuario_responsable,
            accion="PROCESAMIENTO_MENSUAL",
            detalles=f"Período {mes:02d}/{anio}: Se generaron {len(renglones_creados)} renglones (IL-01: {il01_total}, IL-02: {il02_total}) y {disposiciones_nuevas} disposiciones."
        )

        return {
            "success": True,
            "total_renglones": len(renglones_creados),
            "il01_count": il01_total,
            "il02_count": il02_total,
            "disposiciones_creadas": disposiciones_nuevas,
            "mensaje": f"Período {mes:02d}/{anio} procesado exitosamente: {len(renglones_creados)} renglones desglosados."
        }
