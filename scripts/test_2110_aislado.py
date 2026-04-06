import argparse
import csv
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime

import openpyxl
import pandas as pd


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)

import config
from pipeline import AuditorPipeline
from services.furips_reacondicionador import reacondicionar_desde_excel


sys.stdout.reconfigure(encoding="utf-8")

logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join('log', 'test_2110_aislado.log'), mode='w', encoding='utf-8')
    ]
)


PATRONES_FACTURA = [r"factura", r"n[úu]mero.*cuenta", r"cuenta.*cobro", r"num.*fact"]
PATRONES_CODIGO = [r"c[oó]digo.*glosa", r"glosa.*c[oó]digo", r"cod.*glosa", r"tipo.*glosa"]
PATRONES_DESC = [r"anotaci[oó]n", r"observaci[oó]n", r"texto.*glosa", r"descripci[oó]n.*glosa", r"motivo"]
PATRONES_DESC_SEC = [r"descripci[oó]n.*glosa", r"texto.*glosa"]

ESTADOS_EXITOSOS = {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}


def _encontrar_columna(df: pd.DataFrame, patrones: list[str]) -> str | None:
    for patron in patrones:
        for col in df.columns:
            if re.search(patron, str(col), re.IGNORECASE):
                return str(col)
    return None


def _extraer_codigo_de_desc(texto: str) -> str:
    if not texto:
        return ""
    match = re.search(r"\b(\d{4})\b", str(texto))
    return match.group(1) if match else ""


def _cargar_hojas_excel(ruta_excel: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    workbook = openpyxl.load_workbook(ruta_excel, data_only=True)
    ws1 = workbook["Hoja1"] if "Hoja1" in workbook.sheetnames else workbook[workbook.sheetnames[0]]
    ws2 = workbook["Hoja2"] if "Hoja2" in workbook.sheetnames else workbook[workbook.sheetnames[1]]

    headers_1 = [cell.value for cell in next(ws1.iter_rows(min_row=1, max_row=1))]
    headers_2 = [cell.value for cell in next(ws2.iter_rows(min_row=1, max_row=1))]
    df1 = pd.DataFrame(list(ws1.iter_rows(min_row=2, values_only=True)), columns=headers_1)
    df2 = pd.DataFrame(list(ws2.iter_rows(min_row=2, values_only=True)), columns=headers_2)
    return df1, df2


def _filtrar_excel_2110(ruta_excel: str, ruta_salida_excel: str) -> dict:
    df1, df2 = _cargar_hojas_excel(ruta_excel)

    col_factura = _encontrar_columna(df1, PATRONES_FACTURA)
    col_codigo = _encontrar_columna(df1, PATRONES_CODIGO)
    col_desc = _encontrar_columna(df1, PATRONES_DESC)
    col_desc_sec = _encontrar_columna(df1, PATRONES_DESC_SEC)

    if not col_factura:
        raise ValueError("No se encontró columna de factura en Hoja1.")

    codigos = []
    for _, row in df1.iterrows():
        codigo = str(row[col_codigo]).strip() if col_codigo and row.get(col_codigo) is not None else ""
        if not codigo or codigo.lower() == "nan":
            codigo = _extraer_codigo_de_desc(str(row[col_desc]).strip() if col_desc and row.get(col_desc) is not None else "")
            if not codigo and col_desc_sec:
                codigo = _extraer_codigo_de_desc(str(row[col_desc_sec]).strip() if row.get(col_desc_sec) is not None else "")
        codigos.append(codigo)

    df1 = df1.copy()
    df1["__codigo_glosa_filtrado__"] = codigos
    df1_2110 = df1[df1["__codigo_glosa_filtrado__"] == "2110"].copy()
    if df1_2110.empty:
        raise ValueError("No se encontraron glosas 2110 en el Excel.")

    facturas_2110 = set(df1_2110[col_factura].astype(str).str.strip())
    col_factura_h2 = "Número de Factura" if "Número de Factura" in df2.columns else _encontrar_columna(df2, PATRONES_FACTURA)
    if not col_factura_h2:
        raise ValueError("No se encontró columna de factura en Hoja2.")

    df2_2110 = df2[df2[col_factura_h2].astype(str).str.strip().isin(facturas_2110)].copy()
    df1_2110 = df1_2110.drop(columns=["__codigo_glosa_filtrado__"])

    with pd.ExcelWriter(ruta_salida_excel, engine="openpyxl") as writer:
        df1_2110.to_excel(writer, sheet_name="Hoja1", index=False)
        df2_2110.to_excel(writer, sheet_name="Hoja2", index=False)

    return {
        "glosas_2110": int(len(df1_2110)),
        "facturas_2110": int(len(facturas_2110)),
        "ruta_excel_filtrado": ruta_salida_excel,
    }


def _exportar_csv(path: str, rows: list[dict], fieldnames: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def run_test_2110_aislado(modo_target: str = "glosado") -> dict:
    inicio = time.perf_counter()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    invoice_dir = os.path.join(os.getcwd(), "Pruebas")

    salida_dir = os.path.abspath(os.path.join(config.OUTPUT_DIR, "test_2110_aislado", stamp))
    salida_reac_dir = os.path.join(salida_dir, "reacondicionado")
    salida_aud_dir = os.path.join(salida_dir, "auditoria")
    os.makedirs(salida_dir, exist_ok=True)

    ruta_excel_filtrado = os.path.join(salida_dir, "excel_solo_2110.xlsx")
    filtro = _filtrar_excel_2110(ruta_excel, ruta_excel_filtrado)

    logging.info("--- Iniciando test aislado 2110 ---")
    logging.info(f"Excel filtrado: {ruta_excel_filtrado}")
    logging.info(f"Glosas 2110: {filtro['glosas_2110']} | Facturas: {filtro['facturas_2110']}")
    logging.info("La ruta 2110 actual es determinística y no usa IA ni OCR porque se resuelve antes de esas etapas en el pipeline.")

    t0 = time.perf_counter()
    resultado_reac = reacondicionar_desde_excel(
        ruta_excel=ruta_excel_filtrado,
        ruta_furips1=ruta_f1,
        ruta_furips2=ruta_f2,
        salida_dir=salida_reac_dir,
        job_id="test_2110_reac",
        modo_target=modo_target,
        logger_cb=lambda msg, lvl: logging.info(msg),
    )
    duracion_reac = round(time.perf_counter() - t0, 2)

    pipeline = AuditorPipeline(logger_cb=lambda msg, lvl: logging.info(msg))
    t1 = time.perf_counter()
    resultado_aud = pipeline.ejecutar(
        ruta_excel=os.path.abspath(ruta_excel_filtrado),
        ruta_furips1=os.path.abspath(resultado_reac.get("furips1_reacondicionado") or ruta_f1),
        ruta_furips2=os.path.abspath(resultado_reac.get("furips2_reacondicionado") or ruta_f2),
        salida_dir=salida_aud_dir,
        job_id="test_2110_aud",
        invoice_dir=os.path.abspath(invoice_dir),
    )
    duracion_aud = round(time.perf_counter() - t1, 2)

    resultados = list(pipeline.resultados_glosas)
    correcciones = list(pipeline.correcciones)
    errores = list(pipeline.errores)

    exitos = [row for row in resultados if str(row.get("estado", "")).strip().upper() in ESTADOS_EXITOSOS]
    fallos = [row for row in resultados if str(row.get("estado", "")).strip().upper() not in ESTADOS_EXITOSOS]
    conteo_estados = dict(Counter(str(row.get("estado", "")).strip() for row in resultados))

    resumen = {
        "modo_target": modo_target,
        "usa_ia_para_2110": False,
        "usa_ocr_para_2110": False,
        "excel_filtrado": ruta_excel_filtrado,
        "salida_dir": salida_dir,
        "duracion_total_seg": round(time.perf_counter() - inicio, 2),
        "duracion_reac_seg": duracion_reac,
        "duracion_aud_seg": duracion_aud,
        "glosas_2110_filtradas": filtro["glosas_2110"],
        "facturas_2110_filtradas": filtro["facturas_2110"],
        "resultados_total": len(resultados),
        "exitos_total": len(exitos),
        "fallos_total": len(fallos),
        "conteo_por_estado": conteo_estados,
        "errores_validacion": len(errores),
        "correcciones_registradas": len(correcciones),
        "furips1_reacondicionado": resultado_reac.get("furips1_reacondicionado"),
        "furips2_reacondicionado": resultado_reac.get("furips2_reacondicionado"),
        "furips2_corregido": resultado_aud.get("furips2_corregido"),
        "reporte_excel": resultado_aud.get("reporte_excel"),
    }

    resumen_json = os.path.join(salida_dir, "resumen_2110.json")
    with open(resumen_json, "w", encoding="utf-8") as handle:
        json.dump({
            "resumen": resumen,
            "resultado_reac": resultado_reac.get("resumen_control"),
            "resultado_aud": resultado_aud.get("resumen"),
        }, handle, indent=2, ensure_ascii=False)

    resultados_csv = os.path.join(salida_dir, "resultado_glosas_2110.csv")
    _exportar_csv(
        resultados_csv,
        resultados,
        ["fila_excel", "factura", "codigo_glosa", "codigo_padre", "codigo_honorario", "estado", "detalle", "repetida"],
    )

    errores_csv = os.path.join(salida_dir, "errores_2110.csv")
    _exportar_csv(
        errores_csv,
        errores,
        ["factura", "fila_num", "campo", "valor", "mensaje", "severidad"],
    )

    correcciones_csv = os.path.join(salida_dir, "correcciones_2110.csv")
    _exportar_csv(
        correcciones_csv,
        correcciones,
        ["factura", "campo", "valor_anterior", "valor_nuevo", "motivo"],
    )

    logging.info("--- Test aislado 2110 completado ---")
    logging.info(json.dumps(resumen, indent=2, ensure_ascii=False))
    return resumen


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta reacondicionamiento + auditoria solo para glosas 2110")
    parser.add_argument("--modo", default="glosado", choices=["glosado", "reclamado", "auto"])
    args = parser.parse_args()
    run_test_2110_aislado(args.modo)