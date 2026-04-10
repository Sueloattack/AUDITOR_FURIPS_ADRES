import os
import json
import logging
import sys
import argparse
import re
from datetime import datetime

import openpyxl
import pandas as pd

# Asegurar que el directorio raíz está en el path (independiente del CWD)
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)   # CWD = raíz del proyecto para que los paths relativos funcionen

import config
from pipeline import AuditorPipeline
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.parser import parsear_furips, get_campo
from schemas import furips2_schema as f2

# Wrapper para forzar utf-8 e ignorar errores en stdout (por Windows charmap)
sys.stdout.reconfigure(encoding='utf-8')

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join('log', 'test_gigante.log'), mode='w', encoding='utf-8')
    ]
)

PATRONES_FACTURA = [r"factura", r"n[úu]mero.*cuenta", r"cuenta.*cobro", r"num.*fact"]
PATRONES_CODIGO = [r"c[oó]digo.*glosa", r"glosa.*c[oó]digo", r"cod.*glosa", r"tipo.*glosa"]
PATRONES_DESC = [r"anotaci[oó]n", r"observaci[oó]n", r"texto.*glosa", r"descripci[oó]n.*glosa", r"motivo"]
PATRONES_DESC_SEC = [r"descripci[oó]n.*glosa", r"texto.*glosa"]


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


def _filtrar_excel_2108_procedimientos(ruta_excel: str, ruta_salida_excel: str) -> dict:
    df1, df2 = _cargar_hojas_excel(ruta_excel)

    col_factura = _encontrar_columna(df1, PATRONES_FACTURA)
    col_codigo = _encontrar_columna(df1, PATRONES_CODIGO)
    col_desc = _encontrar_columna(df1, PATRONES_DESC)
    col_desc_sec = _encontrar_columna(df1, PATRONES_DESC_SEC)
    col_tipo_elemento = _encontrar_columna(df1, [r"tipo.*elemento", r"elemento"])
    col_desc_glosa = "Descripción Glosa" if "Descripción Glosa" in df1.columns else col_desc_sec

    if not col_factura:
        raise ValueError("No se encontró columna de factura en Hoja1.")
    if not col_tipo_elemento:
        raise ValueError("No se encontró columna de tipo de elemento en Hoja1.")

    codigos = []
    for _, row in df1.iterrows():
        codigo = ""
        if col_desc_glosa:
            texto_glosa = str(row[col_desc_glosa]).strip() if row.get(col_desc_glosa) is not None else ""
            if re.search(r"(^|\b)2108\s*-", texto_glosa, re.IGNORECASE):
                codigo = "2108"
        if not codigo:
            codigo = str(row[col_codigo]).strip() if col_codigo and row.get(col_codigo) is not None else ""
        if not codigo or codigo.lower() == "nan":
            codigo = _extraer_codigo_de_desc(str(row[col_desc]).strip() if col_desc and row.get(col_desc) is not None else "")
            if not codigo and col_desc_sec:
                codigo = _extraer_codigo_de_desc(str(row[col_desc_sec]).strip() if row.get(col_desc_sec) is not None else "")
        codigos.append(codigo)

    df1 = df1.copy()
    df1["__codigo_glosa_filtrado__"] = codigos
    mask_2108_proc = (
        df1["__codigo_glosa_filtrado__"].astype(str).str.strip() == "2108"
    ) & (
        df1[col_tipo_elemento].astype(str).str.strip().str.lower() == "procedimientos"
    )
    df1_2108 = df1[mask_2108_proc].copy()
    if df1_2108.empty:
        raise ValueError("No se encontraron glosas 2108 de procedimientos en el Excel.")

    facturas_2108 = set(df1_2108[col_factura].astype(str).str.strip())
    col_factura_h2 = "Número de Factura" if "Número de Factura" in df2.columns else _encontrar_columna(df2, PATRONES_FACTURA)
    if not col_factura_h2:
        raise ValueError("No se encontró columna de factura en Hoja2.")

    df2_2108 = df2[df2[col_factura_h2].astype(str).str.strip().isin(facturas_2108)].copy()
    df1_2108 = df1_2108.drop(columns=["__codigo_glosa_filtrado__"])

    with pd.ExcelWriter(ruta_salida_excel, engine="openpyxl") as writer:
        df1_2108.to_excel(writer, sheet_name="Hoja1", index=False)
        df2_2108.to_excel(writer, sheet_name="Hoja2", index=False)

    return {
        "glosas_2108_procedimientos": int(len(df1_2108)),
        "facturas_2108_procedimientos": int(len(facturas_2108)),
        "ruta_excel_filtrado": ruta_salida_excel,
    }

def run_test_gigante(modo_target: str = "glosado", ejecutar_post: bool = False):
    print("--- Iniciando prueba gigante: reacondicionamiento + auditoria solo 2108 procedimientos ---")
    print(f"--- Modo target de reacondicionamiento: {modo_target} ---")
    
    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir = os.path.abspath(os.path.join(config.OUTPUT_DIR, "test_gigante"))
    salida_reac_dir = os.path.join(salida_dir, "reacondicionado")
    salida_aud_dir = os.path.join(salida_dir, "auditoria")
    os.makedirs(salida_dir, exist_ok=True)

    ruta_excel_filtrado = os.path.join(salida_dir, "excel_solo_2108_procedimientos.xlsx")
    filtro = _filtrar_excel_2108_procedimientos(ruta_excel, ruta_excel_filtrado)
    print(f"--- Excel filtrado: {ruta_excel_filtrado} ---")
    print(json.dumps(filtro, indent=2, ensure_ascii=False))
    
    invoice_dir = os.path.join(os.getcwd(), "Pruebas")
    job_id_reac = "test_gigante_reac"
    job_id_aud = "test_gigante_aud"

    try:
        resultado_reac = reacondicionar_desde_excel(
            ruta_excel=ruta_excel_filtrado,
            ruta_furips1=ruta_f1,
            ruta_furips2=ruta_f2,
            salida_dir=salida_reac_dir,
            job_id=job_id_reac,
            modo_target=modo_target,
            logger_cb=lambda msg, lvl: logging.info(msg),
        )

        print("\n--- Reacondicionamiento completado con éxito ---")
        print(f"Resultados en: {salida_reac_dir}")
        print(json.dumps(resultado_reac.get("resumen_control"), indent=2, ensure_ascii=False))

        ruta_f1_reac = resultado_reac.get("furips1_reacondicionado")
        ruta_f2_reac = resultado_reac.get("furips2_reacondicionado")
        if not ruta_f1_reac or not os.path.exists(ruta_f1_reac):
            raise RuntimeError("No se generó el FURIPS1 reacondicionado para la auditoría.")
        if not ruta_f2_reac or not os.path.exists(ruta_f2_reac):
            raise RuntimeError("No se generó el FURIPS2 reacondicionado para la auditoría.")

        filas = parsear_furips(ruta_f2_reac, f2.NUM_COLUMNAS) or []

        # Debug solicitado: revisar 3 facturas con lineas reales en FURIPS2 y verificar items.
        facturas_dbg = []
        for item in (resultado_reac.get("resumen_facturas") or []):
            if item.get("estado") != "MANEJAR":
                continue
            factura = item.get("factura")
            lineas_fact = [f for f in filas if get_campo(f, f2.IDX_FACTURA) == factura]
            if lineas_fact:
                facturas_dbg.append(factura)
            if len(facturas_dbg) >= 3:
                break

        print("\n--- Debug 3 facturas en FURIPS2 reacondicionado ---")
        for factura in facturas_dbg:
            print(f"\nFactura: {factura}")
            lineas_fact = [f for f in filas if get_campo(f, f2.IDX_FACTURA) == factura]
            print(f"Lineas conservadas: {len(lineas_fact)}")
            for fila in lineas_fact[:8]:
                print({
                    "tipo": get_campo(fila, f2.IDX_TIPO),
                    "codigo": get_campo(fila, f2.IDX_CODIGO),
                    "desc": get_campo(fila, f2.IDX_DESCRIPCION)[:80],
                    "vlr7": get_campo(fila, f2.IDX_VLR_TOTAL),
                    "vlr8": get_campo(fila, f2.IDX_VLR_RECLAM),
                })

        print("\n--- Iniciando auditoría sobre FURIPS2 reacondicionado ---")
        pipeline = AuditorPipeline(logger_cb=lambda msg, lvl: logging.info(msg))
        resultado_aud = pipeline.ejecutar(
            ruta_excel=os.path.abspath(ruta_excel_filtrado),
            ruta_furips1=os.path.abspath(ruta_f1_reac),
            ruta_furips2=os.path.abspath(ruta_f2_reac),
            salida_dir=salida_aud_dir,
            job_id=job_id_aud,
            invoice_dir=os.path.abspath(invoice_dir),
        )

        print("\n--- Auditoría completada con éxito ---")
        print(f"Resultados en: {salida_aud_dir}")
        print(json.dumps(resultado_aud.get("resumen"), indent=2, ensure_ascii=False))

        resultado_post = {
            "omitido": True,
            "motivo": "Postauditoría 2108 desactivada: el flujo de prueba termina en la auditoría sobre reacondicionado.",
        }
        print("\n--- Post-auditoria 2108 desactivada en este flujo ---")

        print("\n--- Resumen combinado ---")
        print(json.dumps({
            "reacondicionamiento": {
                "excel_filtrado": ruta_excel_filtrado,
                "filtro": filtro,
                "furips1_reacondicionado": ruta_f1_reac,
                "furips2_reacondicionado": ruta_f2_reac,
                "duracion_humana": resultado_reac.get("duracion_humana"),
                "resumen_control": resultado_reac.get("resumen_control"),
            },
            "auditoria": {
                "furips2_corregido": resultado_aud.get("furips2_corregido"),
                "reporte_excel": resultado_aud.get("reporte_excel"),
                "duracion_humana": resultado_aud.get("duracion_humana"),
                "resumen": resultado_aud.get("resumen"),
            },
            "post_auditoria_2108_segura": resultado_post,
        }, indent=2, ensure_ascii=False))
        
    except Exception as e:
        import traceback
        logging.error(f"Error en el test: {e}")
        logging.error(traceback.format_exc())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta reacondicionamiento gigante")
    parser.add_argument("--modo", default="glosado", choices=["glosado", "reclamado", "auto"])
    parser.add_argument("--sin-post", action="store_true", help="Omitir post-auditoria 2108")
    args = parser.parse_args()
    run_test_gigante(args.modo, ejecutar_post=False)
