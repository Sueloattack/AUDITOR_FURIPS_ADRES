from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import openpyxl
import pandas as pd
from pypdf import PdfReader
from reports.excel_reporter import (
    _construir_hoja_correcciones,
    _construir_hoja_resumen,
    _construir_hoja_resultados_glosa,
)


COMPONENT_CODES = {
    "39201", "39202", "39121", "39111", "39304", "39108", "39105", "39103",
    "39107", "39112", "39124", "39215", "39303", "39211", "39212", "39305",
    "39118", "39123", "39125", "39216", "39214", "39207", "39302", "39110",
    "39106", "39126", "39113",
}

HARD_BLOCKING_RULES = {
    "BLOQUEAR_PADRE_VACIO",
    "NO_RECONSTRUIR_SI_EL_FISICO_LO_NIEGA",
}

SOFT_AMBIGUOUS_RULE = "AMBIGUO_ENTRE_BLOQUES"


def _pick_col(df: pd.DataFrame, *candidates: str) -> str:
    for col in candidates:
        if col in df.columns:
            return col
    raise KeyError(f"No se encontro ninguna columna esperada: {candidates}")


def load_resultado_glosas(report_path: Path) -> tuple[openpyxl.Workbook, pd.DataFrame]:
    wb = openpyxl.load_workbook(report_path)
    ws = wb["Resultado Glosas"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    data = list(ws.iter_rows(min_row=2, values_only=True))
    df = pd.DataFrame(data, columns=headers)
    col_glosa = _pick_col(df, "Código Glosa", "Codigo Glosa")
    col_factura = _pick_col(df, "Factura")
    df[col_glosa] = df[col_glosa].astype(str).str.strip()
    df[col_factura] = df[col_factura].astype(str).str.strip()
    return wb, df


def load_sheet_df(wb: openpyxl.Workbook, sheet_name: str) -> pd.DataFrame:
    if sheet_name not in wb.sheetnames:
        return pd.DataFrame()
    ws = wb[sheet_name]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return pd.DataFrame()
    headers = list(rows[0])
    data = rows[1:]
    if not headers:
        return pd.DataFrame()
    return pd.DataFrame(data, columns=headers)


def load_furips(path: Path) -> pd.DataFrame:
    rows = []
    with open(path, encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            parts = line.rstrip("\n\r").split(",")
            if len(parts) < 9:
                parts += [""] * (9 - len(parts))
            rows.append(parts[:9])

    df = pd.DataFrame(
        rows,
        columns=["factura", "consec", "tipo", "codigo", "descripcion", "cantidad", "vu", "vtf", "vtr"],
    )
    for col in ["cantidad", "vu", "vtf", "vtr"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    df["factura"] = df["factura"].astype(str).str.strip()
    df["codigo"] = df["codigo"].astype(str).str.strip()
    df["descripcion"] = df["descripcion"].astype(str)
    return df


def rules_from_detail(detalle: object) -> set[str]:
    text = str(detalle or "")
    if "| Reglas:" not in text:
        return set()
    return {item.strip() for item in text.split("| Reglas:")[1].split(",") if item.strip()}


def candidates_from_detail(detalle: object) -> list[str]:
    text = str(detalle or "")
    match = re.search(r"\(([^)]+)\)", text)
    if not match:
        return []
    return [item.strip() for item in match.group(1).split(",") if item.strip()]


def invalid_parent(parent_code: object) -> bool:
    parent = str(parent_code or "").strip()
    return (not parent) or parent.startswith("39") or parent in COMPONENT_CODES


def exact_block_present(f2: pd.DataFrame, invoice: str, parent: str, honor: str, max_scan: int = 6) -> bool:
    sub = f2[f2["factura"] == str(invoice).strip()].reset_index(drop=True)
    parent_code = str(parent).strip()
    honor_code = str(honor).strip()
    if not parent_code or not honor_code:
        return False

    for idx, row in sub.iterrows():
        if row["codigo"] == parent_code and float(row["cantidad"]) == 0 and float(row["vtr"]) == 0:
            for scan in range(idx + 1, min(idx + 1 + max_scan, len(sub))):
                next_row = sub.iloc[scan]
                if next_row["codigo"] == honor_code:
                    return True
                if float(next_row["cantidad"]) == 0 and float(next_row["vtr"]) == 0 and next_row["codigo"] != parent_code:
                    break
    return False


def valued_parent_candidates(f2: pd.DataFrame, invoice: str, parent: str) -> pd.DataFrame:
    sub = f2[
        (f2["factura"] == str(invoice).strip())
        & (f2["codigo"] == str(parent).strip())
        & (f2["vtr"] > 0)
    ].copy()
    return sub.sort_values(["vtr", "consec"], ascending=[False, True])


def max_consec(f2: pd.DataFrame, invoice: str) -> int:
    vals = pd.to_numeric(f2.loc[f2["factura"] == str(invoice).strip(), "consec"], errors="coerce").fillna(0)
    return int(vals.max()) if len(vals) else 0


def invoice_total(f2: pd.DataFrame, invoice: str) -> int:
    return int(float(f2.loc[f2["factura"] == str(invoice).strip(), "vtr"].sum()))


def _match_invoice_in_name(name: str) -> Optional[str]:
    match = re.search(r"(FECR\d+|FERR\d+|COEX\d+)", name.upper())
    return match.group(1) if match else None


def build_pdf_text_reader(source_path: Optional[Path]):
    if not source_path or not source_path.exists():
        return lambda invoice, max_pages=4: "", lambda: None

    if source_path.is_file() and source_path.suffix.lower() == ".zip":
        zf = zipfile.ZipFile(source_path)
        pdf_map: dict[str, str] = {}
        for name in zf.namelist():
            invoice = _match_invoice_in_name(name)
            if invoice and invoice not in pdf_map:
                pdf_map[invoice] = name

        @lru_cache(maxsize=None)
        def _reader(invoice: str, max_pages: int = 4) -> str:
            member = pdf_map.get(str(invoice).strip().upper())
            if not member:
                return ""
            data = zf.read(member)
            pdf = PdfReader(io.BytesIO(data))
            parts: list[str] = []
            for page in pdf.pages[:max_pages]:
                try:
                    parts.append(page.extract_text() or "")
                except Exception:
                    pass
            return "\n".join(parts)

        return _reader, zf.close

    pdf_map = {}
    for file_path in source_path.rglob("*.pdf"):
        invoice = _match_invoice_in_name(file_path.name)
        if invoice and invoice not in pdf_map:
            pdf_map[invoice] = file_path

    @lru_cache(maxsize=None)
    def _reader(invoice: str, max_pages: int = 4) -> str:
        file_path = pdf_map.get(str(invoice).strip().upper())
        if not file_path:
            return ""
        pdf = PdfReader(str(file_path))
        parts: list[str] = []
        for page in pdf.pages[:max_pages]:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                pass
        return "\n".join(parts)

    return _reader, lambda: None


def pdf_mentions_pair(pdf_text_fn, invoice: str, parent: str, honor: str, skip_if_no_pdf: bool = True) -> bool:
    text = pdf_text_fn(str(invoice).strip())
    if not text:
        return bool(skip_if_no_pdf)
    parent_code = str(parent).strip()
    honor_code = str(honor).strip()
    return bool(parent_code and honor_code and parent_code in text and honor_code in text)


def choose_parent_description(invoice: str, parent: str, original_df: pd.DataFrame, reac_df: pd.DataFrame) -> str:
    sub_orig = original_df[
        (original_df["factura"] == str(invoice).strip())
        & (original_df["codigo"] == str(parent).strip())
        & (original_df["vtr"] > 0)
    ].copy()
    if len(sub_orig):
        desc = str(sub_orig.sort_values(["vtr", "consec"], ascending=[False, True]).iloc[0]["descripcion"] or "").strip()
        if desc and "HONORARIOS" not in desc.upper():
            return desc[:100]

    sub_reac = reac_df[
        (reac_df["factura"] == str(invoice).strip())
        & (reac_df["codigo"] == str(parent).strip())
    ].copy()
    if len(sub_reac):
        desc = str(sub_reac.iloc[0]["descripcion"] or "").strip()
        if desc and "HONORARIOS" not in desc.upper():
            return desc[:100]

    return f"PROCEDIMIENTO {parent}"[:100]


def apply_transform_preserving_value(
    f2: pd.DataFrame,
    original_df: pd.DataFrame,
    reac_df: pd.DataFrame,
    invoice: str,
    parent: str,
    honor: str,
    mode: str,
) -> tuple[pd.DataFrame, bool, str]:
    candidates = valued_parent_candidates(f2, invoice, parent)
    if len(candidates) == 0:
        return f2, False, "No existe linea valorizada del padre en el reacondicionado."

    if mode == "TRANSFORM_UNIQUE":
        if len(candidates) != 1:
            return f2, False, "Hay mas de una linea valorizada del padre; no es transformacion unica."
        target = candidates.iloc[0]
    elif mode == "TRANSFORM_MAX_UNIQUE":
        values = candidates["vtr"].tolist()
        max_value = max(values)
        if values.count(max_value) != 1:
            return f2, False, "No existe un maximo unico valorizado del padre."
        target = candidates[candidates["vtr"] == max_value].iloc[0]
    else:
        return f2, False, f"Modo desconocido: {mode}"

    if exact_block_present(f2, invoice, parent, honor):
        return f2, True, "El bloque ya existe exactamente en el reacondicionado."

    idx = target.name
    original_value = int(float(target["vtr"]))
    before_total = invoice_total(f2, invoice)

    out = f2.copy()
    out.loc[idx, "tipo"] = "2"
    out.loc[idx, "codigo"] = str(parent)
    out.loc[idx, "descripcion"] = choose_parent_description(invoice, parent, original_df, reac_df)
    out.loc[idx, "cantidad"] = 0
    out.loc[idx, "vu"] = 0
    out.loc[idx, "vtf"] = 0
    out.loc[idx, "vtr"] = 0

    honor_row = pd.DataFrame([
        {
            "factura": str(invoice).strip(),
            "consec": str(max_consec(out, invoice) + 1),
            "tipo": "2",
            "codigo": str(honor).strip(),
            "descripcion": f"{parent} HONORARIOS CIRUJANO",
            "cantidad": 1,
            "vu": original_value,
            "vtf": original_value,
            "vtr": original_value,
        }
    ])
    insert_pos = idx + 1
    out = pd.concat([out.iloc[:insert_pos], honor_row, out.iloc[insert_pos:]], ignore_index=True)

    after_total = invoice_total(out, invoice)
    if before_total != after_total:
        return f2, False, f"Guardarrail economico: el total cambio de {before_total} a {after_total}."
    if not exact_block_present(out, invoice, parent, honor):
        return f2, False, "Despues de transformar, el bloque no quedo contiguo."

    return out, True, f"Transformacion segura aplicada conservando total {before_total}."


def classify_action(
    row: pd.Series,
    f2_reac_work: pd.DataFrame,
    pdf_text_fn,
    skip_pdf_if_missing: bool = True,
) -> tuple[str, str, str]:
    factura = str(row["Factura"] or "").strip()
    parent = str(row.get("Código Padre", row.get("Codigo Padre", "")) or "").strip()
    honor = str(row.get("Código Honorario", row.get("Codigo Honorario", "")) or "").strip()
    detalle = str(row["Detalle"] or "")
    reglas = rules_from_detail(detalle)

    if invalid_parent(parent):
        return "NO_TOCAR_BLOQUEADO", "", "Padre vacio, 39xxx o componente; no debe entrar a post seguro."

    if reglas & HARD_BLOCKING_RULES:
        return "NO_TOCAR_BLOQUEADO", "", f"Reglas duras presentes: {', '.join(sorted(reglas & HARD_BLOCKING_RULES))}."

    if exact_block_present(f2_reac_work, factura, parent, honor) and pdf_mentions_pair(pdf_text_fn, factura, parent, honor, skip_if_no_pdf=skip_pdf_if_missing):
        return "PROMOVER_SIN_TOQUE", parent, "El bloque exacto ya existe en el reacondicionado y esta soportado por el fisico."

    if SOFT_AMBIGUOUS_RULE in reglas:
        viable = []
        for candidate in candidates_from_detail(detalle):
            if invalid_parent(candidate):
                continue
            vc = valued_parent_candidates(f2_reac_work, factura, candidate)
            if len(vc) == 1 and pdf_mentions_pair(pdf_text_fn, factura, candidate, honor, skip_if_no_pdf=skip_pdf_if_missing):
                viable.append((candidate, "TRANSFORM_UNIQUE"))
            elif len(vc) > 1:
                values = vc["vtr"].tolist()
                max_value = max(values)
                if values.count(max_value) == 1 and pdf_mentions_pair(pdf_text_fn, factura, candidate, honor, skip_if_no_pdf=skip_pdf_if_missing):
                    viable.append((candidate, "TRANSFORM_MAX_UNIQUE"))
            elif exact_block_present(f2_reac_work, factura, candidate, honor) and pdf_mentions_pair(pdf_text_fn, factura, candidate, honor, skip_if_no_pdf=skip_pdf_if_missing):
                viable.append((candidate, "PROMOVER_SIN_TOQUE"))

        viable = list(dict.fromkeys(viable))
        if len(viable) == 1:
            parent_used, action = viable[0]
            return action, parent_used, f"Ambiguedad resuelta a favor de {parent_used} por candidato unico economico/fisico."
        return "REQUIERE_REVISION_ECONOMICA", "", "Ambiguedad entre bloques sin candidato unico seguro."

    vc = valued_parent_candidates(f2_reac_work, factura, parent)
    if len(vc) == 1 and pdf_mentions_pair(pdf_text_fn, factura, parent, honor, skip_if_no_pdf=skip_pdf_if_missing):
        return "TRANSFORM_UNIQUE", parent, "Existe una unica linea valorizada del padre; transformacion segura posible."

    if len(vc) > 1:
        values = vc["vtr"].tolist()
        max_value = max(values)
        if values.count(max_value) == 1 and pdf_mentions_pair(pdf_text_fn, factura, parent, honor, skip_if_no_pdf=skip_pdf_if_missing):
            return "TRANSFORM_MAX_UNIQUE", parent, "Existe un maximo unico valorizado del padre; transformacion segura posible con cautela."

    return "NO_TOCAR_REVISION", "", "No hay transformacion segura demostrable sin riesgo economico."


def write_furips(df: pd.DataFrame, out_path: Path):
    with open(out_path, "w", encoding="utf-8", newline="\n") as handle:
        for _, row in df.iterrows():
            values = [
                str(row["factura"]),
                str(row["consec"]),
                str(row["tipo"]),
                str(row["codigo"]),
                str(row["descripcion"]),
                str(int(float(row["cantidad"])) if float(row["cantidad"]).is_integer() else row["cantidad"]),
                str(int(float(row["vu"])) if float(row["vu"]).is_integer() else row["vu"]),
                str(int(float(row["vtf"])) if float(row["vtf"]).is_integer() else row["vtf"]),
                str(int(float(row["vtr"])) if float(row["vtr"]).is_integer() else row["vtr"]),
            ]
            handle.write(",".join(values) + "\n")


def _build_final_resultado_glosas(work: pd.DataFrame) -> pd.DataFrame:
    final_df = work.copy()
    if "Padre Usado Safe2108" in final_df.columns and "Código Padre" in final_df.columns:
        mask = final_df["Padre Usado Safe2108"].astype(str).str.strip() != ""
        final_df.loc[mask, "Código Padre"] = final_df.loc[mask, "Padre Usado Safe2108"]
    if "Estado Safe2108" in final_df.columns:
        final_df["Estado"] = final_df["Estado Safe2108"]
    if "Detalle Safe2108" in final_df.columns:
        final_df["Detalle"] = final_df["Detalle Safe2108"]

    keep_cols = [
        col
        for col in [
            "Fila Excel",
            "Factura",
            "Código Glosa",
            "Codigo Glosa",
            "Código Padre",
            "Codigo Padre",
            "Código Honorario",
            "Codigo Honorario",
            "Estado",
            "Detalle",
            "Repetida",
        ]
        if col in final_df.columns
    ]
    return final_df[keep_cols].copy()


def _build_resumen_rows(final_df: pd.DataFrame, changes_df: pd.DataFrame, generated_file: str) -> list[list[Any]]:
    estados = final_df["Estado"].astype(str).str.strip()
    facturas = final_df["Factura"].astype(str).str.strip()
    glosas_exitosas = int((estados == "SUBSANADO_FIRME").sum())
    glosas_fallidas = int((estados != "SUBSANADO_FIRME").sum())
    lineas_corregidas = int((changes_df.get("Estado Nuevo", pd.Series(dtype=str)).astype(str).str.strip() == "SUBSANADO_FIRME").sum())
    return [
        ["AUDITOR FURIPS ADRES — Reporte de Proceso", None],
        ["Generado el:", datetime.now().strftime("%d/%m/%Y %H:%M")],
        [None, None],
        ["Facturas procesadas", int(facturas.nunique())],
        ["Glosas analizadas", int(len(final_df))],
        ["Glosas exitosas", glosas_exitosas],
        ["Glosas fallidas", glosas_fallidas],
        ["Líneas corregidas", lineas_corregidas],
        ["Errores de validación", glosas_fallidas],
        ["Advertencias", 0],
        ["Archivos generados", generated_file],
    ]


def _build_correcciones_df(changes_df: pd.DataFrame) -> pd.DataFrame:
    if changes_df.empty:
        return pd.DataFrame(columns=["Factura", "Campo", "Valor Anterior", "Valor Nuevo", "Motivo"])

    rows: list[dict[str, Any]] = []
    for row in changes_df.to_dict("records"):
        factura = row.get("Factura", "")
        padre_original = row.get("Padre Original", "")
        padre_usado = row.get("Padre Usado", "")
        honorario = row.get("Código Honorario", "")
        estado_original = row.get("Estado Original", "")
        estado_nuevo = row.get("Estado Nuevo", "")
        accion = row.get("Accion", "")
        razon = row.get("Razon", "")

        rows.append(
            {
                "Factura": factura,
                "Campo": "Estado 2108",
                "Valor Anterior": estado_original,
                "Valor Nuevo": estado_nuevo,
                "Motivo": f"{accion} | Padre {padre_original}->{padre_usado} | Honorario {honorario} | {razon}".strip(),
            }
        )

        if padre_original and padre_usado and str(padre_original) != str(padre_usado):
            rows.append(
                {
                    "Factura": factura,
                    "Campo": "Código Padre",
                    "Valor Anterior": padre_original,
                    "Valor Nuevo": padre_usado,
                    "Motivo": razon or accion,
                }
            )

    return pd.DataFrame(rows, columns=["Factura", "Campo", "Valor Anterior", "Valor Nuevo", "Motivo"]).drop_duplicates().reset_index(drop=True)


def write_report(
    work: pd.DataFrame,
    changes_df: pd.DataFrame,
    out_xlsx: Path,
    generated_file: str,
    base_correcciones_df: Optional[pd.DataFrame] = None,
):
    final_df = _build_final_resultado_glosas(work)
    correcciones_df = _build_correcciones_df(changes_df)
    if base_correcciones_df is not None and not base_correcciones_df.empty:
        base_keep = [
            col for col in ["Factura", "Campo", "Valor Anterior", "Valor Nuevo", "Motivo"]
            if col in base_correcciones_df.columns
        ]
        if len(base_keep) == 5:
            base_correcciones_df = base_correcciones_df[base_keep].copy()
            correcciones_df = pd.concat([base_correcciones_df, correcciones_df], ignore_index=True)
            correcciones_df = correcciones_df.fillna("").drop_duplicates().reset_index(drop=True)
    resumen_stats = {
        "facturas_procesadas": int(final_df["Factura"].astype(str).str.strip().nunique()),
        "glosas_analizadas": int(len(final_df)),
        "glosas_exitosas": int((final_df["Estado"].astype(str).str.strip() == "SUBSANADO_FIRME").sum()),
        "glosas_fallidas": int((final_df["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME").sum()),
        "lineas_corregidas": int(len(correcciones_df)),
        "errores_validacion": int((final_df["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME").sum()),
        "advertencias": 0,
        "archivos_generados": generated_file,
    }

    resultados_glosas = []
    glosa_col = "Código Glosa" if "Código Glosa" in final_df.columns else "Codigo Glosa"
    padre_col = "Código Padre" if "Código Padre" in final_df.columns else "Codigo Padre"
    honor_col = "Código Honorario" if "Código Honorario" in final_df.columns else "Codigo Honorario"
    for row in final_df.fillna("").to_dict("records"):
        repetida_raw = str(row.get("Repetida", "")).strip().lower()
        resultados_glosas.append({
            "fila_excel": row.get("Fila Excel", ""),
            "factura": row.get("Factura", ""),
            "codigo_glosa": row.get(glosa_col, ""),
            "codigo_padre": row.get(padre_col, ""),
            "codigo_honorario": row.get(honor_col, ""),
            "estado": row.get("Estado", ""),
            "detalle": row.get("Detalle", ""),
            "repetida": repetida_raw in {"si", "sí", "true", "1"},
        })

    correcciones = []
    for row in correcciones_df.fillna("").to_dict("records"):
        correcciones.append({
            "factura": row.get("Factura", ""),
            "campo": row.get("Campo", ""),
            "valor_anterior": row.get("Valor Anterior", ""),
            "valor_nuevo": row.get("Valor Nuevo", ""),
            "motivo": row.get("Motivo", ""),
        })

    wb = openpyxl.Workbook()
    ws_res = wb.active
    ws_res.title = "Resumen"
    _construir_hoja_resumen(ws_res, resumen_stats)
    ws_glosas = wb.create_sheet("Resultado Glosas")
    _construir_hoja_resultados_glosa(ws_glosas, resultados_glosas)
    ws_cor = wb.create_sheet("Correcciones")
    _construir_hoja_correcciones(ws_cor, correcciones)
    wb.save(out_xlsx)


def reforzar_post_2108_seguro(
    report_path: str,
    furips2_reac_path: str,
    furips2_orig_path: str,
    out_report_path: str,
    out_furips2_path: str,
    facturas_source_path: Optional[str] = None,
    skip_pdf_if_missing: bool = True,
    log_fn: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(message: str):
        if log_fn:
            log_fn(message)

    report = Path(report_path)
    f2_reac_path = Path(furips2_reac_path)
    f2_orig_path = Path(furips2_orig_path)
    out_report = Path(out_report_path)
    out_furips2 = Path(out_furips2_path)
    source_path = Path(facturas_source_path) if facturas_source_path else None

    for path in [report, f2_reac_path, f2_orig_path]:
        if not path.exists():
            raise FileNotFoundError(f"No existe el archivo requerido: {path}")
    if source_path and not source_path.exists():
        raise FileNotFoundError(f"No existe la fuente de facturas: {source_path}")

    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_furips2.parent.mkdir(parents=True, exist_ok=True)

    wb_report, df = load_resultado_glosas(report)
    base_correcciones_df = load_sheet_df(wb_report, "Correcciones")
    col_glosa = _pick_col(df, "Código Glosa", "Codigo Glosa")
    col_padre = _pick_col(df, "Código Padre", "Codigo Padre")
    col_honor = _pick_col(df, "Código Honorario", "Codigo Honorario")
    col_fila = _pick_col(df, "Fila Excel")
    reac_df = load_furips(f2_reac_path)
    orig_df = load_furips(f2_orig_path)
    reac_work = reac_df.copy()

    pdf_text_fn, pdf_cleanup = build_pdf_text_reader(source_path)
    try:
        work = df.copy()
        work["Estado Safe2108"] = work["Estado"]
        work["Accion Safe2108"] = ""
        work["Padre Usado Safe2108"] = work[col_padre]
        work["Detalle Safe2108"] = work["Detalle"]
        work["Valor Factura Reac Base"] = work["Factura"].map(lambda inv: invoice_total(reac_df, str(inv).strip()))
        work["Valor Factura Safe2108"] = work["Factura"].map(lambda inv: invoice_total(reac_work, str(inv).strip()))

        changes: list[dict[str, Any]] = []
        processed_keys: set[tuple[str, str, str]] = set()

        mask = (
            (work[col_glosa].astype(str).str.strip() == "2108")
            & (work["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME")
        )

        for idx, row in work[mask].iterrows():
            factura = str(row["Factura"] or "").strip()
            honor = str(row[col_honor] or "").strip()

            action, parent_used, reason = classify_action(
                row=row,
                f2_reac_work=reac_work,
                pdf_text_fn=pdf_text_fn,
                skip_pdf_if_missing=skip_pdf_if_missing,
            )

            if action == "PROMOVER_SIN_TOQUE":
                work.at[idx, "Estado Safe2108"] = "SUBSANADO_FIRME"
                work.at[idx, "Accion Safe2108"] = action
                work.at[idx, "Padre Usado Safe2108"] = parent_used
                work.at[idx, "Detalle Safe2108"] = f"{row['Detalle']} | Safe2108: {reason}"
                changes.append(
                    {
                        "Fila Excel": row[col_fila],
                        "Factura": factura,
                        "Padre Original": row[col_padre],
                        "Padre Usado": parent_used,
                        "Código Honorario": honor,
                        "Estado Original": row["Estado"],
                        "Estado Nuevo": "SUBSANADO_FIRME",
                        "Accion": action,
                        "Razon": reason,
                    }
                )
                continue

            if action in {"TRANSFORM_UNIQUE", "TRANSFORM_MAX_UNIQUE"}:
                key = (factura, parent_used, honor)
                if key not in processed_keys:
                    before_total = invoice_total(reac_work, factura)
                    new_reac, ok, transform_reason = apply_transform_preserving_value(
                        f2=reac_work,
                        original_df=orig_df,
                        reac_df=reac_df,
                        invoice=factura,
                        parent=parent_used,
                        honor=honor,
                        mode=action,
                    )
                    after_total = invoice_total(new_reac, factura)
                    if ok and before_total == after_total:
                        reac_work = new_reac
                        processed_keys.add(key)
                        changes.append(
                            {
                                "Fila Excel": row[col_fila],
                                "Factura": factura,
                                "Padre Original": row[col_padre],
                                "Padre Usado": parent_used,
                                "Código Honorario": honor,
                                "Estado Original": row["Estado"],
                                "Estado Nuevo": "SUBSANADO_FIRME",
                                "Accion": action,
                                "Razon": transform_reason,
                            }
                        )
                    else:
                        work.at[idx, "Estado Safe2108"] = "REQUIERE_REVISION_ECONOMICA"
                        work.at[idx, "Accion Safe2108"] = "REVERTIDO_GUARDARRAIL"
                        work.at[idx, "Padre Usado Safe2108"] = parent_used
                        work.at[idx, "Detalle Safe2108"] = f"{row['Detalle']} | Safe2108: {transform_reason}"
                        continue

                if exact_block_present(reac_work, factura, parent_used, honor):
                    work.at[idx, "Estado Safe2108"] = "SUBSANADO_FIRME"
                    work.at[idx, "Accion Safe2108"] = action
                    work.at[idx, "Padre Usado Safe2108"] = parent_used
                    work.at[idx, "Detalle Safe2108"] = f"{row['Detalle']} | Safe2108: {reason}"
                else:
                    work.at[idx, "Estado Safe2108"] = "REQUIERE_REVISION_ECONOMICA"
                    work.at[idx, "Accion Safe2108"] = "NO_QUEDO_BLOQUE_EXACTO"
                    work.at[idx, "Padre Usado Safe2108"] = parent_used
                    work.at[idx, "Detalle Safe2108"] = f"{row['Detalle']} | Safe2108: la transformacion no dejo bloque exacto."
                continue

            final_state = "REQUIERE_REVISION_ECONOMICA" if action != "NO_TOCAR_BLOQUEADO" else "NO_SUBSANABLE_AUTOMATICO"
            work.at[idx, "Estado Safe2108"] = final_state
            work.at[idx, "Accion Safe2108"] = action
            work.at[idx, "Padre Usado Safe2108"] = parent_used
            work.at[idx, "Detalle Safe2108"] = f"{row['Detalle']} | Safe2108: {reason}"

        work["Valor Factura Safe2108"] = work["Factura"].map(lambda inv: invoice_total(reac_work, str(inv).strip()))
        changes_df = pd.DataFrame(changes).drop_duplicates()

        write_report(work, changes_df, out_report, out_furips2.name, base_correcciones_df=base_correcciones_df)
        write_furips(reac_work, out_furips2)

        final_df = _build_final_resultado_glosas(work)

        drift = []
        for invoice in sorted(set(work["Factura"].astype(str))):
            base_total = invoice_total(reac_df, invoice)
            safe_total = invoice_total(reac_work, invoice)
            if base_total != safe_total:
                drift.append({"factura": invoice, "base": base_total, "safe": safe_total})

        total_2108 = int((work[col_glosa].astype(str).str.strip() == "2108").sum())
        before_nonfirm = int(((work[col_glosa].astype(str).str.strip() == "2108") & (work["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME")).sum())
        after_nonfirm = int(((work[col_glosa].astype(str).str.strip() == "2108") & (work["Estado Safe2108"].astype(str).str.strip() != "SUBSANADO_FIRME")).sum())

        glosas_exitosas_finales = int((final_df["Estado"].astype(str).str.strip() == "SUBSANADO_FIRME").sum())
        glosas_fallidas_finales = int((final_df["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME").sum())

        summary = {
            "mode": "seguro",
            "total_2108": total_2108,
            "no_firmes_antes": before_nonfirm,
            "no_firmes_despues": after_nonfirm,
            "reducidas": before_nonfirm - after_nonfirm,
            "bloques_transformados_promovidos": int(len(changes_df)),
            "facturas_drift_economico": int(len(drift)),
            "drift_economico": drift,
            "glosas_exitosas_finales": glosas_exitosas_finales,
            "glosas_fallidas_finales": glosas_fallidas_finales,
            "reporte_post": str(out_report),
            "furips2_post": str(out_furips2),
        }

        _log(
            "[SAFE2108] "
            + f"2108 total={total_2108} | no firmes antes={before_nonfirm} | despues={after_nonfirm} | "
            + f"reducidas={before_nonfirm - after_nonfirm} | drift={len(drift)}"
        )
        return summary
    finally:
        pdf_cleanup()