"""Justificación de novedades por rango y cobertura de licencias."""
from datetime import date, timedelta
from types import SimpleNamespace
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Min, Max
from ..models import Agente, TipoLicencia, NovedadAsistencia
from .horarios import HorarioService
from ..validators import validar_certificado
from .auditoria import registrar_auditoria


class JustificacionService:
    """
    Servicio centralizado para la aplicación, actualización, edición y desvinculación
    de novedades de asistencia vinculadas a formularios oficiales de justificación
    (Licencias médicas, especiales, permisos o inasistencias).
    """

    @classmethod
    @transaction.atomic
    def aplicar_justificacion(
        cls,
        agente: Agente,
        fecha_desde: date,
        fecha_hasta: date,
        formulario_numero: str,
        estado: str = "LIC",
        tipo_licencia: TipoLicencia = None,
        suplente: Agente = None,
        observaciones: str = "",
        adjunto=None,
        usuario=None,
        formulario_original: str = None,
        fecha_desde_original: date = None,
        fecha_hasta_original: date = None,
        ip: str = None
    ) -> dict:
        if fecha_desde > fecha_hasta:
            raise ValueError("La fecha 'Desde' no puede ser posterior a la fecha 'Hasta'.")

        if suplente and suplente.id == agente.id:
            raise ValueError(
                f"Incompatibilidad detectada: El docente titular {agente.nombre_completo} "
                f"no puede seleccionarse como su propio suplente."
            )

        if estado not in ["LIC", "LT", "P", "I"]:
            estado = "LIC"

        if adjunto:
            try:
                adjunto = validar_certificado(adjunto)
            except ValidationError as exc:
                raise ValueError(exc.messages[0])

        form_num_limpio = formulario_numero.strip() if formulario_numero else ""
        form_orig_limpio = formulario_original.strip() if formulario_original else ""

        # 1. Identificar registros históricos previamente asociados a este formulario o bloque
        forms_busqueda = {f for f in [form_num_limpio, form_orig_limpio] if f}

        qs_anteriores = NovedadAsistencia.objects.filter(agente=agente)
        if forms_busqueda:
            qs_anteriores = qs_anteriores.filter(formulario_numero__in=forms_busqueda)
        elif fecha_desde_original and fecha_hasta_original:
            qs_anteriores = qs_anteriores.filter(fecha__range=(fecha_desde_original, fecha_hasta_original))
        else:
            qs_anteriores = qs_anteriores.none()

        # Preservar adjunto previo si no se subió uno nuevo y existía constancia
        adjunto_existente = None
        if not adjunto and qs_anteriores.filter(adjunto_certificado__isnull=False).exclude(adjunto_certificado="").exists():
            nov_con_adj = qs_anteriores.filter(adjunto_certificado__isnull=False).exclude(adjunto_certificado="").first()
            adjunto_existente = nov_con_adj.adjunto_certificado

        # 2. Desvincular días que quedan fuera del nuevo intervalo [fecha_desde, fecha_hasta]
        qs_sobrantes = qs_anteriores.exclude(fecha__range=(fecha_desde, fecha_hasta))
        dias_desvinculados = 0
        for nov_sob in qs_sobrantes:
            nov_sob.formulario_numero = None
            nov_sob.tipo_licencia = None
            nov_sob.suplente = None
            nov_sob.estado = "I"  # Restaurar a inasistencia injustificada sin respaldo
            if usuario:
                nov_sob.registrado_por = usuario
            nov_sob.save()
            dias_desvinculados += 1

        # 3. Registrar o actualizar cada día en el nuevo intervalo [fecha_desde, fecha_hasta]
        dias_procesados = 0
        cur = fecha_desde
        while cur <= fecha_hasta:
            nov, _ = NovedadAsistencia.objects.get_or_create(
                agente=agente,
                fecha=cur,
                defaults={"estado": estado, "registrado_por": usuario}
            )
            nov.estado = estado
            nov.formulario_numero = form_num_limpio or None
            nov.tipo_licencia = tipo_licencia
            nov.suplente = suplente
            if observaciones:
                nov.observaciones = observaciones
            if adjunto:
                nov.adjunto_certificado = adjunto
            elif adjunto_existente and not nov.adjunto_certificado:
                nov.adjunto_certificado = adjunto_existente

            if usuario:
                nov.registrado_por = usuario
            nov.save()
            dias_procesados += 1
            cur += timedelta(days=1)

        # 4. Registrar en Auditoría
        accion_auditoria = "MODIFICACION_JUSTIFICACION" if dias_desvinculados > 0 else "REGISTRO_JUSTIFICACION"
        detalles = (
            f"Formulario {form_num_limpio or 'S/N'} para {agente.nombre_completo}: "
            f"nuevo rango {fecha_desde.strftime('%d/%m/%Y')} al {fecha_hasta.strftime('%d/%m/%Y')} ({dias_procesados} días). "
            f"Estado: {estado} | Lic: {tipo_licencia.codigo if tipo_licencia else 'S/C'} | "
            f"Suplente: {suplente.nombre_completo if suplente else 'Ninguno'}."
        )
        if dias_desvinculados > 0:
            detalles += f" Días desvinculados fuera de rango restaurados a Inasistencia (I): {dias_desvinculados}."

        registrar_auditoria(
            usuario=usuario,
            accion=accion_auditoria,
            detalles=detalles,
            ip=ip
        )

        return {
            "success": True,
            "dias_procesados": dias_procesados,
            "dias_desvinculados": dias_desvinculados,
            "fecha_desde": fecha_desde,
            "fecha_hasta": fecha_hasta,
            "formulario_numero": form_num_limpio,
        }


class CoberturaLicenciaService:
    """Cobertura de licencias a nivel de designación (sin crear designaciones SUP).

    Cuando a un docente se le registra una licencia con suplente, su(s) designación(es)
    pasa(n) a mostrar «Cubierta por <suplente> · finaliza el dd/mm (restan N días)».
    Se calcula a partir de las novedades de asistencia, por lo que al terminar el período
    la designación vuelve sola a la normalidad (no hay nada que cerrar ni limpiar)."""

    ESTADOS_COBERTURA = ("LIC", "LT", "P")
    SEPARACION_MAX_DIAS = 4  # tolera fines de semana y feriados puntuales dentro de un mismo período

    @classmethod
    def _tramos(cls, novedades):
        """Agrupa novedades (ya ordenadas por fecha) en tramos continuos del mismo suplente/formulario."""
        tramos = []
        por_clave = {}
        for nov in novedades:
            clave = (nov.suplente_id, nov.formulario_numero or "")
            por_clave.setdefault(clave, []).append(nov)
        for lista in por_clave.values():
            actual = None
            for nov in lista:
                if actual and (nov.fecha - actual["hasta"]).days <= cls.SEPARACION_MAX_DIAS:
                    actual["hasta"] = nov.fecha
                else:
                    actual = {
                        "suplente": nov.suplente,
                        "formulario": nov.formulario_numero or "",
                        "estado": nov.estado,
                        "desde": nov.fecha,
                        "hasta": nov.fecha,
                    }
                    tramos.append(actual)
        return tramos

    @classmethod
    def por_agentes(cls, agente_ids, hoy=None):
        """Devuelve {agente_id: info} con la cobertura vigente o próxima de cada docente.

        info: suplente, formulario, estado, desde, hasta, dias_restantes (0 = último día),
        en_curso (False si la licencia aún no empezó). Los docentes sin cobertura no figuran."""
        hoy = hoy or date.today()
        agente_ids = list(agente_ids)
        if not agente_ids:
            return {}
        novedades = (
            NovedadAsistencia.objects.filter(
                agente_id__in=agente_ids, estado__in=cls.ESTADOS_COBERTURA,
                suplente__isnull=False, fecha__gte=hoy - timedelta(days=cls.SEPARACION_MAX_DIAS * 2),
            )
            .select_related("suplente")
            .order_by("agente_id", "fecha")
        )
        por_agente = {}
        for nov in novedades:
            por_agente.setdefault(nov.agente_id, []).append(nov)

        resultado = {}
        for agente_id, lista in por_agente.items():
            tramos = [t for t in cls._tramos(lista) if t["hasta"] >= hoy]
            if not tramos:
                continue
            en_curso = [t for t in tramos if t["desde"] <= hoy]
            elegido = min(en_curso, key=lambda t: t["desde"]) if en_curso else min(tramos, key=lambda t: t["desde"])
            elegido = dict(elegido)
            elegido["en_curso"] = elegido["desde"] <= hoy
            elegido["dias_restantes"] = (elegido["hasta"] - hoy).days
            resultado[agente_id] = elegido
        return resultado


def ids_con_catedra(agentes, fecha):
    """IDs de agentes con al menos una franja horaria en la fecha (cambio 18). Sábado/domingo: ninguno."""
    if fecha.weekday() >= 5:
        return set()
    return {ag.id for ag in agentes if HorarioService.franjas_en_fecha_precargadas(ag, fecha)}


class GrillaAsistenciaService:
    """Arma la grilla de asistencia diaria (solo docentes con cátedra ese día)."""

    @classmethod
    def construir(cls, fecha_sel):
        """Devuelve (agentes_activos, filas, resumen_dia) para la fecha."""
        agentes = Agente.objects.filter(activo=True).prefetch_related("designaciones", "designaciones__materia", "designaciones__materia__carrera", "designaciones__horarios").order_by("apellido", "nombre")
        novedades_dict = {n.agente_id: n for n in NovedadAsistencia.objects.filter(fecha=fecha_sel).select_related("tipo_licencia", "suplente")}

        # Días de período y rangos reales de fechas para formularios físicos registrados
        forms_nums = [n.formulario_numero for n in novedades_dict.values() if n.formulario_numero]
        forms_info = {}
        if forms_nums:
            qs_forms = NovedadAsistencia.objects.filter(
                agente_id__in=[ag.id for ag in agentes],
                formulario_numero__in=forms_nums
            ).values("agente_id", "formulario_numero").annotate(
                total_dias=Count("id"),
                min_fecha=Min("fecha"),
                max_fecha=Max("fecha")
            )
            for item in qs_forms:
                forms_info[(item["agente_id"], item["formulario_numero"])] = {
                    "total_dias": item["total_dias"],
                    "min_fecha": item["min_fecha"],
                    "max_fecha": item["max_fecha"],
                }

        agentes_sin_form = [ag.id for ag in agentes if novedades_dict.get(ag.id) and not novedades_dict.get(ag.id).formulario_numero and novedades_dict.get(ag.id).estado != 'PR']
        consecutivos_dict = {}
        if agentes_sin_form:
            novs_futuras = NovedadAsistencia.objects.filter(
                agente_id__in=agentes_sin_form,
                fecha__gte=fecha_sel,
                fecha__lte=fecha_sel + timedelta(days=60)
            ).values("agente_id", "fecha", "estado").order_by("agente_id", "fecha")

            from collections import defaultdict
            por_ag = defaultdict(dict)
            for nf in novs_futuras:
                por_ag[nf["agente_id"]][nf["fecha"]] = nf["estado"]

            for aid, fechas_map in por_ag.items():
                estado_base = novedades_dict[aid].estado
                conteo = 0
                cur = fecha_sel
                while cur in fechas_map and fechas_map[cur] == estado_base:
                    conteo += 1
                    cur += timedelta(days=1)
                consecutivos_dict[aid] = max(1, conteo)

        ids_visibles = ids_con_catedra(agentes, fecha_sel)
        filas = []
        for ag in agentes:
            if ag.id not in ids_visibles:
                continue  # cambios 18 y 20: sin cátedras ese día (o fin de semana) no se listan
            nov = novedades_dict.get(ag.id)
            estado_actual = nov.estado if nov else "PR"
            franjas_hoy = HorarioService.franjas_en_fecha_precargadas(ag, fecha_sel)
            desigs_hoy = [SimpleNamespace(materia=f["materia"], horas_catedra=f["horas_catedra"]) for f in franjas_hoy]
            total_hs_hoy = sum(f["horas_catedra"] for f in franjas_hoy)

            dias_periodo = 1
            fecha_desde_periodo = fecha_sel
            fecha_hasta_periodo = fecha_sel

            if nov:
                if nov.formulario_numero and (ag.id, nov.formulario_numero) in forms_info:
                    info_f = forms_info[(ag.id, nov.formulario_numero)]
                    dias_periodo = info_f["total_dias"]
                    fecha_desde_periodo = info_f["min_fecha"]
                    fecha_hasta_periodo = info_f["max_fecha"]
                elif ag.id in consecutivos_dict:
                    dias_periodo = consecutivos_dict[ag.id]
                    fecha_desde_periodo = fecha_sel
                    fecha_hasta_periodo = fecha_sel + timedelta(days=dias_periodo - 1)

            tiene_lic_activa = (nov is not None and nov.estado in ["LIC", "LT"] and bool(nov.formulario_numero))
            lic_info_str = ""
            if tiene_lic_activa:
                if nov.tipo_licencia:
                    lic_info_str = f"{nov.tipo_licencia.articulo} ({nov.tipo_licencia.codigo}) - {nov.tipo_licencia.nombre}"
                else:
                    lic_info_str = f"Licencia {nov.estado}"

            filas.append({
                "agente": ag,
                "novedad": nov,
                "estado": estado_actual,
                "dias_periodo": dias_periodo,
                "fecha_desde_periodo": fecha_desde_periodo,
                "fecha_hasta_periodo": fecha_hasta_periodo,
                "tiene_catedra_hoy": len(desigs_hoy) > 0,
                "desigs_hoy": desigs_hoy,
                "horas_hoy": total_hs_hoy,
                "tiene_licencia_activa": tiene_lic_activa,
                "licencia_activa_info": lic_info_str,
            })

        resumen_dia = {
            "total_agentes": len(filas),
            "presentes": sum(1 for f in filas if f["estado"] in ["PR", "Presente"]),
            "inasistencias": sum(1 for f in filas if f["estado"] == "I"),
            "licencias": sum(1 for f in filas if f["estado"] in ["LIC", "LT"]),
            "permisos": sum(1 for f in filas if f["estado"] == "P"),
        }
        return agentes, filas, resumen_dia
