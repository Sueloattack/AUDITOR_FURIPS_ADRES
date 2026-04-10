import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from pipeline import AuditorPipeline
from services.excel_reader import _encontrar_columna, _extraer_codigo_de_desc
from services.furips_reacondicionador import reacondicionar_desde_excel

PATRONES_FACTURA = [r"factura", r"n[úu]mero.*cuenta", r"cuenta.*cobro", r"num.*fact"]
PATRONES_CODIGO = [r"c[oó]digo.*glosa", r"glosa.*c[oó]digo", r"cod.*glosa", r"tipo.*glosa"]
PATRONES_DESC = [r"anotaci[oó]n", r"observaci[oó]n", r"texto.*glosa", r"descripci[oó]n.*glosa", r"motivo"]
PATRONES_DESC_SEC = [r"descripci[oó]n.*glosa", r"texto.*glosa"]

FACTURAS_OBJETIVO = [
    "FECR338322",
    "FERR1530",
    "FECR339426",
    "FECR341618",
    "FECR334455",
    "FECR335320",
    "FECR343144",
    "FECR341570",
    "FERR1178",
    "FECR340700",
    "FECR336418",
    "FECR342511",
    "FECR336687",
    "FECR341308",
    "FECR334892",
    "FECR335867",
    "FERR1514",
    "FECR291433",
    "FECR341656",
    "FECR335846",
    "FECR343117",
    "FECR341628",
    "FECR343298",
    "FECR336369",
    "FECR342598",
    "FECR291024",
    "FECR342136",
    "FECR341595",
    "FECR333809",
    "FECR332320",
    "FECR334253",
]


def _cargar_hojas_excel(ruta_excel: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    df1 = pd.read_excel(ruta_excel, sheet_name="Hoja1", dtype=str).fillna("")
    df2 = pd.read_excel(ruta_excel, sheet_name="Hoja2", dtype=str).fillna("")
    return df1, df2


def main() -> int:
    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    invoice_dir = os.path.abspath("Pruebas")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = os.path.abspath(os.path.join("outputs", f"test_2108_dirigido_{stamp}"))
    out_reac = os.path.join(out_root, "reacondicionado")
    out_aud = os.path.join(out_root, "auditoria")
    os.makedirs(out_root, exist_ok=True)

    df1, df2 = _cargar_hojas_excel(ruta_excel)
    col_factura = _encontrar_columna(df1, PATRONES_FACTURA)
    col_codigo = _encontrar_columna(df1, PATRONES_CODIGO)
    col_desc = _encontrar_columna(df1, PATRONES_DESC)
    col_desc_sec = _encontrar_columna(df1, PATRONES_DESC_SEC)
    col_tipo_elemento = _encontrar_columna(df1, [r"tipo.*elemento", r"elemento"])
    col_desc_glosa = "Descripción Glosa" if "Descripción Glosa" in df1.columns else col_desc_sec
    col_factura_h2 = "Número de Factura" if "Número de Factura" in df2.columns else _encontrar_columna(df2, PATRONES_FACTURA)

    codigos = []
    for _, row in df1.iterrows():
        codigo = ""
        if col_desc_glosa:
            texto_glosa = str(row[col_desc_glosa]).strip() if row.get(col_desc_glosa) is not None else ""
            if pd.notna(texto_glosa) and re.search(r"(^|\\b)2108\\s*-", texto_glosa, re.IGNORECASE):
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
    facturas_objetivo = {str(factura).strip() for factura in FACTURAS_OBJETIVO}
    mask = (
        (df1["__codigo_glosa_filtrado__"].astype(str).str.strip() == "2108")
        & (df1[col_tipo_elemento].astype(str).str.strip().str.lower() == "procedimientos")
        & (df1[col_factura].astype(str).str.strip().isin(facturas_objetivo))
    )
    df1_reac = df1[df1[col_factura].astype(str).str.strip().isin(facturas_objetivo)].copy().drop(columns=["__codigo_glosa_filtrado__"])
    df1_sel = df1[mask].copy().drop(columns=["__codigo_glosa_filtrado__"])
    df2_sel = df2[df2[col_factura_h2].astype(str).str.strip().isin(facturas_objetivo)].copy()

    if df1_reac.empty:
        raise RuntimeError("No se encontraron glosas para las facturas objetivo del reacondicionamiento.")
    if df1_sel.empty:
        raise RuntimeError("No se encontraron glosas 2108 de procedimientos para las facturas objetivo.")

    ruta_excel_reac = os.path.join(out_root, "excel_todas_las_glosas_facturas_dirigidas.xlsx")
    ruta_excel_filtrado = os.path.join(out_root, "excel_2108_procedimientos_facturas_dirigidas.xlsx")
    with pd.ExcelWriter(ruta_excel_reac, engine="openpyxl") as writer:
        df1_reac.to_excel(writer, sheet_name="Hoja1", index=False)
        df2_sel.to_excel(writer, sheet_name="Hoja2", index=False)

    with pd.ExcelWriter(ruta_excel_filtrado, engine="openpyxl") as writer:
        df1_sel.to_excel(writer, sheet_name="Hoja1", index=False)
        df2_sel.to_excel(writer, sheet_name="Hoja2", index=False)

    resultado_reac = reacondicionar_desde_excel(
        ruta_excel=ruta_excel_reac,
        ruta_furips1=ruta_f1,
        ruta_furips2=ruta_f2,
        salida_dir=out_reac,
        job_id="test_2108_dirigido_reac",
        modo_target="glosado",
        logger_cb=lambda msg, lvl: print(f"[REACOND][{lvl}] {msg}", flush=True),
    )

    pipeline = AuditorPipeline(logger_cb=lambda msg, lvl: print(f"[AUDIT][{lvl}] {msg}", flush=True))
    resultado_aud = pipeline.ejecutar(
        ruta_excel=os.path.abspath(ruta_excel_filtrado),
        ruta_furips1=os.path.abspath(resultado_reac.get("furips1_reacondicionado")),
        ruta_furips2=os.path.abspath(resultado_reac.get("furips2_reacondicionado")),
        salida_dir=out_aud,
        job_id="test_2108_dirigido_aud",
        invoice_dir=invoice_dir,
    )

    reporte = resultado_aud.get("reporte_excel")
    summary_rows = []
    wb = openpyxl.load_workbook(reporte, data_only=True)
    ws = wb[wb.sheetnames[1] if len(wb.sheetnames) > 1 else wb.sheetnames[0]]
    headers = [cell.value for cell in ws[1]]
    header_map = {str(v).strip(): idx for idx, v in enumerate(headers) if v is not None}
    idx_fila = header_map.get("Fila Excel")
    idx_factura = header_map.get("Factura")
    idx_glosa = header_map.get("Código Glosa")
    idx_padre = header_map.get("Código Padre")
    idx_hon = header_map.get("Código Honorario")
    idx_estado = header_map.get("Estado")
    idx_detalle = header_map.get("Detalle")
    for row in ws.iter_rows(min_row=2, values_only=True):
        factura = str(row[idx_factura]).strip() if idx_factura is not None and row[idx_factura] is not None else ""
        if factura not in FACTURAS_OBJETIVO:
            continue
        summary_rows.append(
            {
                "fila_excel": row[idx_fila] if idx_fila is not None else None,
                "factura": factura,
                "codigo_glosa": row[idx_glosa] if idx_glosa is not None else None,
                "codigo_padre": row[idx_padre] if idx_padre is not None else None,
                "codigo_honorario": row[idx_hon] if idx_hon is not None else None,
                "estado": row[idx_estado] if idx_estado is not None else None,
                "detalle": row[idx_detalle] if idx_detalle is not None else None,
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    ruta_csv = os.path.join(out_root, "resumen_facturas_dirigidas.csv")
    summary_df.to_csv(ruta_csv, index=False, encoding="utf-8-sig")

    conteo = {}
    conteo_global_estados = summary_df["estado"].value_counts(dropna=False).to_dict() if not summary_df.empty else {}
    for factura in FACTURAS_OBJETIVO:
        sub = summary_df[summary_df["factura"] == factura]
        conteo[factura] = {
            "glosas": int(len(sub)),
            "estados": sub["estado"].value_counts(dropna=False).to_dict() if not sub.empty else {},
        }

    resultado_final = {
        "out_root": out_root,
        "excel_reacondicionamiento": ruta_excel_reac,
        "excel_filtrado_auditoria": ruta_excel_filtrado,
        "furips2_reacondicionado": resultado_reac.get("furips2_reacondicionado"),
        "furips2_corregido": resultado_aud.get("furips2_corregido"),
        "reporte_excel": reporte,
        "resumen_csv": ruta_csv,
        "resumen_aud": resultado_aud.get("resumen"),
        "conteo_global_estados": conteo_global_estados,
        "conteo_por_factura": conteo,
    }
    ruta_json = os.path.join(out_root, "resultado_dirigido.json")
    Path(ruta_json).write_text(json.dumps(resultado_final, indent=2, ensure_ascii=False), encoding="utf-8")
    print("=== RESULTADO DIRIGIDO ===", flush=True)
    print(json.dumps(resultado_final, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
