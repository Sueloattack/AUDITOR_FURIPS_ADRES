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
    wb = openpyxl.Workbook()

    # ─── Hoja 1: Resumen ──────────────────────────────────────────────
    ws_res = wb.active
    ws_res.title = "Resumen"
    _construir_hoja_resumen(ws_res, resumen)

    # ─── Hoja 2: Correcciones ─────────────────────────────────────────
    ws_cor = wb.create_sheet("Correcciones")
    _construir_hoja_correcciones(ws_cor, correcciones)

    # ─── Hoja 3: Errores de Validación ────────────────────────────────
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
