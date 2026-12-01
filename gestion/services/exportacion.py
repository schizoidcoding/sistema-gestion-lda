"""Exportación a Excel: planilla mensual oficial y parte diario de asistencia."""
import io
import openpyxl
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from datetime import date
from ..models import Agente, NovedadAsistencia, RenglonMensual, Feriado
from .horarios import HorarioService
from .constantes import DIAS_MAP


class ExportadorExcelService:
    @classmethod
    def generar_reporte_mensual(cls, mes: int, anio: int) -> io.BytesIO:
        wb = openpyxl.Workbook()
        ws_resumen = wb.active
        ws_resumen.title = f"Resumen {mes:02d}-{anio}"

        ws_il01 = wb.create_sheet(title=f"Cuadro IL-01 ({mes:02d}-{anio})")
        ws_il02 = wb.create_sheet(title=f"Cuadro IL-02 ({mes:02d}-{anio})")

        fnt_titulo = Font(name="Segoe UI", size=14, bold=True, color="1E1E1E")
        fnt_subtitulo = Font(name="Segoe UI", size=10, italic=True, color="4B5563")
        fnt_cabecera = Font(name="Segoe UI", size=10, bold=True, color="1E1E1E")
        fnt_datos = Font(name="Segoe UI", size=9, color="1E1E1E")
        fnt_bold = Font(name="Segoe UI", size=9, bold=True, color="1E1E1E")

        fill_header = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        fill_zebra = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

        thin = Side(border_style="thin", color="CBD5E1")
        border_box = Border(left=thin, right=thin, top=thin, bottom=thin)

        columnas = [
            ("N°", 5),
            ("Oficina", 8),
            ("Legajo", 10),
            ("DNI", 12),
            ("Apellido y Nombre", 28),
            ("Revista", 10),
            ("Materia / Cátedra", 25),
            ("Carrera", 25),
            ("Hs Cat.", 8),
            ("Desde", 12),
            ("Hasta", 12),
            ("N° Formulario", 14),
            ("Art.", 14),
            ("Cód.", 8),
            ("Disposición", 16),
            ("Observaciones / Suplente", 32),
        ]

        for ws, cuadro_nombre, titulo_texto in [
            (ws_il01, "IL-01", f"CUADRO IL-01 — LICENCIAS POR ENFERMEDAD Y ATENCIÓN FAMILIAR (OFICINA 1452) — {mes:02d}/{anio}"),
            (ws_il02, "IL-02", f"CUADRO IL-02 — INASISTENCIAS, PERMISOS Y OTRAS CAUSALES (OFICINA 1452) — {mes:02d}/{anio}"),
        ]:
            ws.views.sheetView[0].showGridLines = True

            ws.merge_cells("A1:P1")
            ws["A1"] = "IESETyFP (Instituto de Educación Superior de Educación Técnica y Formación Profesional) — Resistencia, Chaco"
            ws["A1"].font = fnt_titulo
            ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

            ws.merge_cells("A2:P2")
            ws["A2"] = titulo_texto
            ws["A2"].font = fnt_subtitulo
            ws["A2"].alignment = Alignment(horizontal="left", vertical="center")

            for col_idx, (col_name, col_width) in enumerate(columnas, start=1):
                cell = ws.cell(row=4, column=col_idx, value=col_name)
                cell.font = fnt_cabecera
                cell.fill = fill_header
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border_box
                ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = col_width

            renglones = RenglonMensual.objects.filter(
                mes=mes, anio=anio, cuadro=cuadro_nombre
            ).select_related("agente", "disposicion").order_by(
                "agente__apellido", "agente__nombre", "desde", "materia_nombre"
            )

            row_num = 5
            for idx, r in enumerate(renglones, start=1):
                disp_str = r.disposicion.numero_formateado if r.disposicion else "—"
                valores = [
                    idx,
                    r.oficina,
                    r.agente.legajo,
                    r.agente.dni,
                    r.agente.nombre_completo,
                    r.situacion_revista,
                    r.materia_nombre,
                    r.carrera_nombre,
                    r.horas_afectadas,
                    r.desde.strftime("%d/%m/%Y"),
                    r.hasta.strftime("%d/%m/%Y"),
                    r.formulario_numero or "—",
                    r.articulo,
                    r.codigo_licencia,
                    disp_str,
                    r.observaciones or "—",
                ]

                is_even = (idx % 2 == 0)
                for col_idx, val in enumerate(valores, start=1):
                    c = ws.cell(row=row_num, column=col_idx, value=val)
                    c.font = fnt_datos
                    c.border = border_box
                    if is_even:
                        c.fill = fill_zebra
                    if col_idx in [1, 2, 3, 6, 9, 10, 11, 12, 14, 15]:
                        c.alignment = Alignment(horizontal="center", vertical="center")
                    else:
                        c.alignment = Alignment(horizontal="left", vertical="center")
                row_num += 1

            ws.row_dimensions[4].height = 28

        ws_resumen.views.sheetView[0].showGridLines = True
        ws_resumen.merge_cells("A1:G1")
        ws_resumen["A1"] = f"RESUMEN ESTADÍSTICO DE ASISTENCIA — PERÍODO {mes:02d}/{anio}"
        ws_resumen["A1"].font = fnt_titulo

        cab_resumen = ["DNI", "Legajo", "Docente", "Presentes (PR)", "Inasistencias (I)", "Permisos (P)", "Licencias (LIC/LT)"]
        for c_idx, h in enumerate(cab_resumen, 1):
            c = ws_resumen.cell(row=3, column=c_idx, value=h)
            c.font = fnt_cabecera
            c.fill = fill_header
            c.border = border_box
            c.alignment = Alignment(horizontal="center")
            ws_resumen.column_dimensions[openpyxl.utils.get_column_letter(c_idx)].width = 20

        agentes = Agente.objects.filter(activo=True).order_by("apellido", "nombre")
        r_idx = 4
        for ag in agentes:
            novs = NovedadAsistencia.objects.filter(agente=ag, fecha__year=anio, fecha__month=mes)
            c_pr = novs.filter(estado="PR").count()
            c_i = novs.filter(estado="I").count()
            c_p = novs.filter(estado="P").count()
            c_lic = novs.filter(estado__in=["LIC", "LT"]).count()

            fila = [ag.dni, ag.legajo, ag.nombre_completo, c_pr, c_i, c_p, c_lic]
            for col_num, val in enumerate(fila, 1):
                cell = ws_resumen.cell(row=r_idx, column=col_num, value=val)
                cell.font = fnt_datos
                cell.border = border_box
                if col_num in [1, 2, 4, 5, 6, 7]:
                    cell.alignment = Alignment(horizontal="center")
            r_idx += 1

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output


class ExportadorAsistenciaDiariaService:
    """Planilla imprimible (.xlsx) del parte de asistencia de un día.

    Solo lista a los docentes con cátedra ese día; sábados y domingos se
    informan como día no laboral."""

    ESTADOS = {
        "PR": "Presente", "I": "Inasistencia", "P": "Permiso",
        "LIC": "Licencia médica / especial", "LT": "Largo tratamiento",
    }

    @classmethod
    def filas_del_dia(cls, fecha: date) -> list[dict]:
        agentes = Agente.objects.filter(activo=True).order_by("apellido", "nombre").prefetch_related(
            "designaciones__materia__carrera", "designaciones__horarios"
        )
        novedades = {
            n.agente_id: n for n in NovedadAsistencia.objects.filter(fecha=fecha).select_related("tipo_licencia", "suplente")
        }
        filas = []
        for ag in agentes:
            franjas = HorarioService.franjas_en_fecha_precargadas(ag, fecha)
            if not franjas:
                continue
            nov = novedades.get(ag.pk)
            filas.append({"agente": ag, "franjas": franjas, "novedad": nov,
                          "estado": nov.estado if nov else "PR"})
        return filas

    @classmethod
    def generar(cls, fecha: date) -> io.BytesIO:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = fecha.strftime("%d-%m-%Y")
        fnt_t = Font(name="Segoe UI", size=13, bold=True)
        fnt_h = Font(name="Segoe UI", size=10, bold=True)
        fnt_d = Font(name="Segoe UI", size=9)
        fill_h = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        thin = Side(border_style="thin", color="94A3B8")
        box = Border(left=thin, right=thin, top=thin, bottom=thin)

        dia = DIAS_MAP[fecha.weekday()]
        ws.merge_cells("A1:I1")
        ws["A1"] = "IESETyFP — Parte diario de asistencia docente"
        ws["A1"].font = fnt_t
        ws.merge_cells("A2:I2")
        ws["A2"] = f"{dia} {fecha.strftime('%d/%m/%Y')}"
        ws["A2"].font = fnt_h

        feriado = Feriado.objects.filter(fecha=fecha).first()
        fila_n = 3
        if feriado:
            ws.merge_cells(start_row=fila_n, start_column=1, end_row=fila_n, end_column=9)
            ws.cell(row=fila_n, column=1, value=f"Día inhábil: {feriado.descripcion} ({feriado.get_tipo_display()})").font = fnt_d
            fila_n += 1

        if fecha.weekday() >= 5:
            ws.merge_cells(start_row=fila_n, start_column=1, end_row=fila_n, end_column=9)
            ws.cell(row=fila_n, column=1, value="Día no laboral (sábado/domingo): no corresponde parte de asistencia.").font = fnt_h
            ws.column_dimensions["A"].width = 60
            salida = io.BytesIO()
            wb.save(salida)
            salida.seek(0)
            return salida

        fila_n += 1
        columnas = [("N°", 5), ("Docente", 30), ("DNI", 12), ("Legajo", 12), ("Cátedras del día", 44),
                    ("Hs", 6), ("Estado", 22), ("Formulario", 14), ("Firma", 22)]
        for i, (nombre, ancho) in enumerate(columnas, 1):
            c = ws.cell(row=fila_n, column=i, value=nombre)
            c.font, c.fill, c.border = fnt_h, fill_h, box
            c.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = ancho
        fila_n += 1

        for idx, f in enumerate(cls.filas_del_dia(fecha), 1):
            catedras = "; ".join(
                f"{fr['materia'].nombre} ({fr['materia'].carrera.codigo})" for fr in f["franjas"]
            )
            horas = sum(fr["horas_catedra"] or 0 for fr in f["franjas"])
            nov = f["novedad"]
            valores = [idx, f["agente"].nombre_completo, f["agente"].dni, f["agente"].legajo, catedras, horas,
                       cls.ESTADOS.get(f["estado"], f["estado"]),
                       (nov.formulario_numero if nov and nov.formulario_numero else ""), ""]
            for col, val in enumerate(valores, 1):
                c = ws.cell(row=fila_n, column=col, value=val)
                c.font, c.border = fnt_d, box
                c.alignment = Alignment(wrap_text=True, vertical="center",
                                        horizontal="center" if col in (1, 3, 4, 6, 8) else "left")
            ws.row_dimensions[fila_n].height = 26
            fila_n += 1

        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        salida = io.BytesIO()
        wb.save(salida)
        salida.seek(0)
        return salida
