"""
Generador de reporte Excel para el Validador de Planos (Circular 022).
"""
from __future__ import annotations

import os
from typing import Dict, List
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


def generar_reporte_validacion(resultado: Dict, ruta_salida: str) -> str:
    """
    Genera un archivo Excel con los hallazgos de validación.

    Args:
        resultado: Diccionario con clave 'findings' (lista de hallazgos)
        ruta_salida: Ruta donde guardar el .xlsx

    Returns:
        Ruta absoluta del archivo generado.
    """
    wb = Workbook()

    # ─── Estilos ──────────────────────────────────────────────────
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    error_fill = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
    warn_fill = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")
    ok_fill = PatternFill(start_color="F0FDF4", end_color="F0FDF4", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin"), right=Side(style="thin"),
        top=Side(style="thin"), bottom=Side(style="thin"),
    )

    def style_header(ws, row, ncols):
        for col in range(1, ncols + 1):
            cell = ws.cell(row=row, column=col)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = thin_border

    def style_data(ws, row, ncols, severity):
        fill = error_fill if severity == "ERROR" else (warn_fill if severity == "ADVERTENCIA" else ok_fill)
        for col in range(1, ncols + 1):
            cell = ws.cell(row=row, column=col)
            cell.fill = fill
            cell.border = thin_border
            cell.alignment = Alignment(vertical="center")

    # ─── Hoja 1: Hallazgos ────────────────────────────────────────
    ws1 = wb.active
    ws1.title = "Hallazgos"
    headers = ["Rule ID", "Categoría", "Severidad", "Código Glosa", "Factura",
               "Línea", "Campo", "Valor Actual", "Valor Esperado", "Mensaje", "Sugerencia"]
    for col, h in enumerate(headers, 1):
        ws1.cell(row=1, column=col, value=h)
    style_header(ws1, 1, len(headers))

    findings = resultado.get("findings", [])
    for i, f in enumerate(findings, start=2):
        ws1.cell(row=i, column=1, value=f.get("rule_id", ""))
        ws1.cell(row=i, column=2, value=f.get("category", ""))
        ws1.cell(row=i, column=3, value=f.get("severity", ""))
        ws1.cell(row=i, column=4, value=f.get("glosa_code", ""))
        ws1.cell(row=i, column=5, value=f.get("factura", ""))
        ws1.cell(row=i, column=6, value=f.get("linea"))
        ws1.cell(row=i, column=7, value=f.get("campo", ""))
        ws1.cell(row=i, column=8, value=str(f.get("valor_actual", "")))
        ws1.cell(row=i, column=9, value=str(f.get("valor_esperado", "")))
        ws1.cell(row=i, column=10, value=f.get("mensaje", ""))
        ws1.cell(row=i, column=11, value=f.get("sugerencia", ""))
        style_data(ws1, i, len(headers), f.get("severity", "INFO"))

    # Ajustar anchos
    col_widths = [10, 16, 10, 12, 20, 7, 18, 15, 15, 60, 50]
    for col, w in enumerate(col_widths, 1):
        ws1.column_dimensions[get_column_letter(col)].width = w

    # ─── Hoja 2: Resumen ──────────────────────────────────────────
    ws2 = wb.create_sheet("Resumen")
    stats = [
        ("Job ID", resultado.get("job_id", "")),
        ("Estado", resultado.get("status", "")),
        ("✅ Pasados", resultado.get("passed", 0)),
        ("⚠ Advertencias", resultado.get("warnings", 0)),
        ("❌ Errores", resultado.get("errors", 0)),
        ("Total Hallazgos", len(findings)),
        ("Duración", resultado.get("duracion_humana", "")),
    ]
    for i, (label, value) in enumerate(stats, start=1):
        ws2.cell(row=i, column=1, value=label).font = Font(bold=True)
        ws2.cell(row=i, column=2, value=value)
    ws2.column_dimensions["A"].width = 20
    ws2.column_dimensions["B"].width = 30

    # ─── Hoja 3: Por Factura ──────────────────────────────────────
    ws3 = wb.create_sheet("Por Factura")
    ws3_headers = ["Factura", "Errores", "Advertencias", "Total"]
    for col, h in enumerate(ws3_headers, 1):
        ws3.cell(row=1, column=col, value=h)
    style_header(ws3, 1, len(ws3_headers))

    por_factura = resultado.get("resumen_por_factura", {})
    for i, (factura, info) in enumerate(sorted(por_factura.items()), start=2):
        ws3.cell(row=i, column=1, value=factura)
        ws3.cell(row=i, column=2, value=info.get("errors", 0))
        ws3.cell(row=i, column=3, value=info.get("warnings", 0))
        ws3.cell(row=i, column=4, value=info.get("errors", 0) + info.get("warnings", 0))
        sev = "ERROR" if info.get("errors", 0) > 0 else ("ADVERTENCIA" if info.get("warnings", 0) > 0 else "INFO")
        style_data(ws3, i, len(ws3_headers), sev)
    for col in range(1, 5):
        ws3.column_dimensions[get_column_letter(col)].width = 22

    # ─── Guardar ──────────────────────────────────────────────────
    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)
    wb.save(ruta_salida)
    return os.path.abspath(ruta_salida)
