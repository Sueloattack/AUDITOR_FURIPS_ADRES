"""
Generador de Reportes Excel — Paso 2.6.
Produce el archivo .xlsx final con dos hojas:
  1. Correcciones: cambios campo por campo aplicados
  2. Errores: líneas rechazadas por validación con motivo
"""
import os
from typing import List, Dict, Any
from datetime import datetime
import openpyxl
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side, numbers as xl_numbers
)
from openpyxl.utils import get_column_letter


# ─── Paleta de colores ───────────────────────────────────────────────
COLOR_HEADER   = "1E293B"   # Azul oscuro
COLOR_CORRECTO = "D1FAE5"   # Verde claro
COLOR_CORRECTO_DEBIL = "ECFCCB"   # Verde lima claro
COLOR_ERROR    = "FEE2E2"   # Rojo claro
COLOR_WARN     = "FEF9C3"   # Amarillo claro
COLOR_BAND1    = "F8FAFC"   # Blanco grisáceo
COLOR_BAND2    = "EFF6FF"   # Azul muy claro


def _estilo_header(ws, fila: int, columnas: List[str]):
    fill   = PatternFill("solid", fgColor=COLOR_HEADER)
    font   = Font(bold=True, color="FFFFFF", name="Calibri", size=11)
    align  = Alignment(horizontal="center", vertical="center", wrap_text=True)
    border = Border(
        bottom=Side(style="medium", color="334155"),
    )
    for col_idx, col_name in enumerate(columnas, start=1):
        cell = ws.cell(row=fila, column=col_idx, value=col_name)
        cell.fill   = fill
        cell.font   = font
        cell.alignment = align
        cell.border = border


def _celda(ws, fila: int, col: int, valor, fill_color: str = None, bold: bool = False):
    cell = ws.cell(row=fila, column=col, value=valor)
    cell.font      = Font(name="Calibri", size=10, bold=bold)
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    if fill_color:
        cell.fill = PatternFill("solid", fgColor=fill_color)
    return cell


def generar_reporte(
    correcciones: List[Dict[str, Any]],
    errores_validacion: List[Dict[str, Any]],
    resumen: Dict[str, Any],
    ruta_salida: str,
    resultados_glosas: List[Dict[str, Any]] = None,
) -> str:
    """
    Genera el reporte Excel completo.

    Args:
        correcciones: Lista de dicts con las correcciones aplicadas.
            Cada dict: {factura, campo, valor_anterior, valor_nuevo, motivo}
        errores_validacion: Lista de dicts con errores por fila.
            Cada dict: {factura, fila_num, campo, valor, mensaje, severidad}
        resumen: Dict con estadísticas del proceso.
        ruta_salida: Ruta donde guardar el .xlsx

    Returns:
        Ruta del archivo generado.
    """
    resultados_glosas = resultados_glosas or []
    wb = openpyxl.Workbook()

    # ─── Hoja 1: Resumen ──────────────────────────────────────────────
    ws_res = wb.active
    ws_res.title = "Resumen"
    _construir_hoja_resumen(ws_res, resumen)

    # ─── Hoja 2: Resultado por Glosa ──────────────────────────────────
    ws_glosas = wb.create_sheet("Resultado Glosas")
    _construir_hoja_resultados_glosa(ws_glosas, resultados_glosas)

    # ─── Hoja 3: Correcciones ─────────────────────────────────────────
    ws_cor = wb.create_sheet("Correcciones")
    _construir_hoja_correcciones(ws_cor, correcciones)

    # ─── Hoja 4: Errores de Validación ────────────────────────────────
    ws_err = wb.create_sheet("Errores Validación")
    _construir_hoja_errores(ws_err, errores_validacion)

    try:
        wb.save(ruta_salida)
    except PermissionError:
        # Si el archivo está abierto, intentar guardar con un nombre alternativo
        timestamp = datetime.now().strftime("%H%M%S")
        base, ext = os.path.splitext(ruta_salida)
        nueva_ruta = f"{base}_{timestamp}{ext}"
        wb.save(nueva_ruta)
        return nueva_ruta

    return ruta_salida


def _construir_hoja_resumen(ws, resumen: dict):
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 35
    ws.column_dimensions["B"].width = 25

    # Título
    title = ws.cell(row=1, column=1, value="AUDITOR FURIPS ADRES — Reporte de Proceso")
    title.font      = Font(bold=True, size=14, color="1E293B", name="Calibri")
    title.fill      = PatternFill("solid", fgColor="DBEAFE")
    title.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells("A1:B1")
    ws.row_dimensions[1].height = 30

    # Fecha
    ws.cell(row=2, column=1, value="Generado el:").font    = Font(italic=True, size=9, color="64748B")
    ws.cell(row=2, column=2, value=datetime.now().strftime("%d/%m/%Y %H:%M")).font = Font(italic=True, size=9)

    datos = [
        ("Facturas procesadas",            resumen.get("facturas_procesadas", 0)),
        ("Glosas analizadas",              resumen.get("glosas_analizadas", 0)),
        ("Glosas exitosas",                resumen.get("glosas_exitosas", 0)),
        ("Glosas fallidas",                resumen.get("glosas_fallidas", 0)),
        ("Líneas corregidas",              resumen.get("lineas_corregidas", 0)),
        ("Errores de validación",          resumen.get("errores_validacion", 0)),
        ("Advertencias",                   resumen.get("advertencias", 0)),
        ("Archivos generados",             resumen.get("archivos_generados", "")),
    ]
    for i, (label, valor) in enumerate(datos, start=4):
        c_label = ws.cell(row=i, column=1, value=label)
        c_label.font      = Font(bold=True, name="Calibri", size=10)
        c_label.fill      = PatternFill("solid", fgColor="F1F5F9" if i % 2 == 0 else "FFFFFF")
        c_label.alignment = Alignment(horizontal="left", vertical="center")

        c_val = ws.cell(row=i, column=2, value=valor)
        c_val.font      = Font(name="Calibri", size=10)
        c_val.fill      = PatternFill("solid", fgColor="F1F5F9" if i % 2 == 0 else "FFFFFF")
        c_val.alignment = Alignment(horizontal="center", vertical="center")


def _construir_hoja_resultados_glosa(ws, resultados_glosas: List[dict]):
    ws.sheet_view.showGridLines = False
    cols = [
        "Fila Excel", "Factura", "Código Glosa", "Código Padre",
        "Código Honorario", "Estado", "Detalle", "Repetida"
    ]
    widths = [10, 18, 14, 16, 18, 16, 70, 10]
    _estilo_header(ws, 1, cols)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, resultado in enumerate(resultados_glosas, start=2):
        estado = str(resultado.get("estado", "")).upper()
        if estado in {"SUBSANADO", "SUBSANADO_FIRME"}:
            bg = COLOR_CORRECTO
        elif estado == "SUBSANADO_DEBIL":
            bg = COLOR_CORRECTO_DEBIL
        elif estado in {"ERROR", "NO SUBSANADO", "NO_SUBSANADO", "NO_SUBSANABLE_AUTOMATICO"}:
            bg = COLOR_ERROR
        else:
            bg = COLOR_WARN

        _celda(ws, r, 1, resultado.get("fila_excel", ""), bg)
        _celda(ws, r, 2, resultado.get("factura", ""), bg)
        _celda(ws, r, 3, resultado.get("codigo_glosa", ""), bg)
        _celda(ws, r, 4, resultado.get("codigo_padre", ""), bg)
        _celda(ws, r, 5, resultado.get("codigo_honorario", ""), bg)
        _celda(ws, r, 6, estado, bg, bold=True)
        _celda(ws, r, 7, resultado.get("detalle", ""), bg)
        _celda(ws, r, 8, "Sí" if resultado.get("repetida") else "No", bg)
        ws.row_dimensions[r].height = 18


def _construir_hoja_correcciones(ws, correcciones: List[dict]):
    ws.sheet_view.showGridLines = False
    cols = ["Factura", "Campo", "Valor Anterior", "Valor Nuevo", "Motivo"]
    widths = [22, 22, 30, 30, 50]
    _estilo_header(ws, 1, cols)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, corr in enumerate(correcciones, start=2):
        bg = COLOR_BAND1 if r % 2 == 0 else COLOR_BAND2
        _celda(ws, r, 1, corr.get("factura", ""),         bg)
        _celda(ws, r, 2, corr.get("campo", ""),           bg)
        _celda(ws, r, 3, corr.get("valor_anterior", ""),  COLOR_ERROR)
        _celda(ws, r, 4, corr.get("valor_nuevo", ""),     COLOR_CORRECTO, bold=True)
        _celda(ws, r, 5, corr.get("motivo", ""),          bg)
        ws.row_dimensions[r].height = 18


def _construir_hoja_errores(ws, errores: List[dict]):
    ws.sheet_view.showGridLines = False
    cols = ["Fila", "Factura", "Campo", "Valor", "Mensaje", "Severidad"]
    widths = [8, 22, 22, 20, 55, 14]
    _estilo_header(ws, 1, cols)
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, err in enumerate(errores, start=2):
        sev = err.get("severidad", "ERROR")
        bg  = COLOR_ERROR if sev == "ERROR" else COLOR_WARN
        _celda(ws, r, 1, err.get("fila_num", ""),   bg)
        _celda(ws, r, 2, err.get("factura", ""),    bg)
        _celda(ws, r, 3, err.get("campo", ""),      bg)
        _celda(ws, r, 4, err.get("valor", ""),      bg)
        _celda(ws, r, 5, err.get("mensaje", ""),    bg)
        _celda(ws, r, 6, sev,                       bg, bold=True)
        ws.row_dimensions[r].height = 18


def generar_reporte_reacondicionamiento(
    resumen_facturas: List[Dict[str, Any]],
    ruta_salida: str,
    resumen_control: Dict[str, Any] = None,
) -> str:
    """
    Genera reporte imprimible por factura del reacondicionamiento.

    Columnas requeridas:
    - FACTURA
    - VALOR RECLAMADO
    - VALOR APROBADO
    - VALOR GLOSADO
    - % DE GLOSA
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Resumen Facturas"
    ws.sheet_view.showGridLines = False

    columnas = [
        "FACTURA",
        "VALOR RECLAMADO",
        "VALOR APROBADO",
        "VALOR GLOSADO",
        "% DE GLOSA",
        "GLOSAS FACTURA",
    ]
    _estilo_header(ws, 1, columnas)

    anchos = [22, 20, 20, 20, 14, 16]
    for i, w in enumerate(anchos, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    for r, item in enumerate(resumen_facturas or [], start=2):
        bg = COLOR_BAND1 if r % 2 == 0 else COLOR_BAND2
        _celda(ws, r, 1, item.get("factura", ""), bg)

        c2 = _celda(ws, r, 2, int(item.get("valor_reclamado", 0) or 0), bg)
        c2.number_format = '#,##0'

        c3 = _celda(ws, r, 3, int(item.get("valor_aprobado", 0) or 0), bg)
        c3.number_format = '#,##0'

        c4 = _celda(ws, r, 4, int(item.get("valor_glosado", 0) or 0), bg)
        c4.number_format = '#,##0'

        porcentaje = float(item.get("porcentaje_glosa", 0.0) or 0.0) / 100.0
        c5 = _celda(ws, r, 5, porcentaje, bg)
        c5.number_format = xl_numbers.BUILTIN_FORMATS[10]  # 0.00%

        _celda(ws, r, 6, int(item.get("glosas_factura", 0) or 0), bg)

    # Agrega nota de impresion para trazabilidad operativa.
    fila_nota = (len(resumen_facturas) if resumen_facturas else 0) + 3
    ws.merge_cells(start_row=fila_nota, start_column=1, end_row=fila_nota, end_column=6)
    nota = ws.cell(
        row=fila_nota,
        column=1,
        value="Reporte generado automaticamente durante el reacondicionamiento previo a auditoria.",
    )
    nota.font = Font(italic=True, size=9, color="475569")
    nota.alignment = Alignment(horizontal="left", vertical="center")

    # Hoja de control para saber cuantas glosas/facturas se van a manejar.
    if resumen_control:
        ws_ctl = wb.create_sheet("Control")
        ws_ctl.sheet_view.showGridLines = False
        ws_ctl.column_dimensions["A"].width = 40
        ws_ctl.column_dimensions["B"].width = 20
        _estilo_header(ws_ctl, 1, ["METRICA", "VALOR"])
        datos_ctl = [
            ("Glosas totales en Excel", resumen_control.get("glosas_totales_excel", 0)),
            ("Glosas a manejar", resumen_control.get("glosas_a_manejar", 0)),
            ("Facturas totales", resumen_control.get("facturas_totales", 0)),
            ("Facturas a manejar", resumen_control.get("facturas_a_manejar", 0)),
            ("Facturas excluidas", resumen_control.get("facturas_excluidas", 0)),
        ]
        for i, (label, valor) in enumerate(datos_ctl, start=2):
            bg = COLOR_BAND1 if i % 2 == 0 else COLOR_BAND2
            _celda(ws_ctl, i, 1, label, bg, bold=True)
            _celda(ws_ctl, i, 2, valor, bg)

    try:
        wb.save(ruta_salida)
    except PermissionError:
        timestamp = datetime.now().strftime("%H%M%S")
        base, ext = os.path.splitext(ruta_salida)
        ruta_alt = f"{base}_{timestamp}{ext}"
        wb.save(ruta_alt)
        return ruta_alt

    return ruta_salida
