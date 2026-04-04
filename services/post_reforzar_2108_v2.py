from __future__ import annotations

import io
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict
from datetime import datetime

import openpyxl
import pandas as pd
from pypdf import PdfReader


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


def load_furips2(path: Path) -> pd.DataFrame:
    rows = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.rstrip("\n\r").split(",")
            if len(parts) < 9:
                parts = parts + ([""] * (9 - len(parts)))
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


def invoice_to_pdf_name_map(zf: zipfile.ZipFile) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in zf.namelist():
        m = re.search(r"_(FECR\d+|FERR\d+|COEX\d+)_", name)
        if m:
            out[m.group(1)] = name
    return out


def make_pdf_text_reader(zf: zipfile.ZipFile, pdf_map: dict[str, str]):
    @lru_cache(maxsize=None)
    def _pdf_text(invoice: str, max_pages: int = 4) -> str:
        name = pdf_map.get(invoice)
        if not name:
            return ""
        data = zf.read(name)
        reader = PdfReader(io.BytesIO(data))
        parts: list[str] = []
        for page in reader.pages[:max_pages]:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                pass
        return "\n".join(parts)

    return _pdf_text


def rules_from_detail(detalle: object) -> set[str]:
    s = str(detalle or "")
    if "| Reglas:" not in s:
        return set()
    return {x.strip() for x in s.split("| Reglas:")[1].split(",") if x.strip()}


def candidate_parents_from_detail(detalle: object) -> list[str]:
    s = str(detalle or "")
    m = re.search(r"\(([^)]+)\)", s)
    if not m:
        return []
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


def invalid_parent(parent_code: object) -> bool:
    p = str(parent_code or "").strip()
    return (not p) or p.startswith("39") or p in COMPONENT_CODES


def exact_block_present(f2: pd.DataFrame, invoice: str, parent: str, honorario: str, max_scan: int = 6) -> bool:
    sub = f2[f2["factura"] == str(invoice).strip()].reset_index(drop=True)
    p = str(parent).strip()
    h = str(honorario).strip()
    if not p or not h:
        return False

    for i, row in sub.iterrows():
        if row["codigo"] == p and float(row["cantidad"]) == 0 and float(row["vtr"]) == 0:
            for j in range(i + 1, min(i + 1 + max_scan, len(sub))):
                r = sub.iloc[j]
                if r["codigo"] == h:
                    return True
                if float(r["cantidad"]) == 0 and float(r["vtr"]) == 0 and r["codigo"] != p:
                    break
    return False


def max_consec(f2: pd.DataFrame, invoice: str) -> int:
    vals = pd.to_numeric(f2.loc[f2["factura"] == invoice, "consec"], errors="coerce").fillna(0)
    return int(vals.max()) if len(vals) else 0


def original_parent_row(f2_original: pd.DataFrame, invoice: str, parent: str):
    sub = f2_original[
        (f2_original["factura"] == str(invoice).strip())
        & (f2_original["codigo"] == str(parent).strip())
        & (f2_original["vtr"] > 0)
    ]
    if len(sub) == 0:
        return None
    return sub.sort_values(["vtr", "consec"], ascending=[False, True]).iloc[0]


def choose_parent_description(invoice: str, parent: str, orig_row, f2_reac: pd.DataFrame) -> str:
    if orig_row is not None:
        desc = str(orig_row["descripcion"] or "").strip()
        if desc and "HONORARIOS" not in desc.upper():
            return desc[:100]

    sub = f2_reac[
        (f2_reac["factura"] == str(invoice).strip()) & (f2_reac["codigo"] == str(parent).strip())
    ]
    if len(sub):
        desc = str(sub.iloc[0]["descripcion"] or "").strip()
        if desc and "HONORARIOS" not in desc.upper():
            return desc[:100]

    return f"PROCEDIMIENTO {parent}"[:100]


def pdf_mentions_pair(pdf_text_fn, invoice: str, parent: str, honorario: str) -> bool:
    txt = pdf_text_fn(str(invoice).strip())
    p = str(parent).strip()
    h = str(honorario).strip()
    return bool(txt and p and h and p in txt and h in txt)


def insert_min_block(
    f2_corr: pd.DataFrame,
    f2_orig: pd.DataFrame,
    f2_reac: pd.DataFrame,
    invoice: str,
    parent: str,
    honorario: str,
) -> tuple[pd.DataFrame, bool]:
    if exact_block_present(f2_corr, invoice, parent, honorario):
        return f2_corr, False

    orig_row = original_parent_row(f2_orig, invoice, parent)
    if orig_row is None:
        return f2_corr, False

    value = int(float(orig_row["vtr"]))
    parent_desc = choose_parent_description(invoice, parent, orig_row, f2_reac)
    consec = max_consec(f2_corr, invoice) + 1

    parent_row = {
        "factura": invoice,
        "consec": str(consec),
        "tipo": "2",
        "codigo": str(parent),
        "descripcion": parent_desc,
        "cantidad": "0",
        "vu": "0",
        "vtf": "0",
        "vtr": "0",
    }
    honor_row = {
        "factura": invoice,
        "consec": str(consec + 1),
        "tipo": "2",
        "codigo": str(honorario),
        "descripcion": f"{parent} HONORARIOS CIRUJANO",
        "cantidad": "1",
        "vu": str(value),
        "vtf": str(value),
        "vtr": str(value),
    }

    sub_idx = f2_corr.index[f2_corr["factura"] == invoice]
    insert_pos = sub_idx.max() + 1 if len(sub_idx) else len(f2_corr)

    top = f2_corr.iloc[:insert_pos]
    bottom = f2_corr.iloc[insert_pos:]
    patched = pd.concat([top, pd.DataFrame([parent_row, honor_row]), bottom], ignore_index=True)
    return patched, True


def try_promote_exact(row: pd.Series, f2_corr: pd.DataFrame, pdf_text_fn) -> tuple[bool, str]:
    parent = str(row.get("Código Padre", row.get("Codigo Padre", "")) or "").strip()
    honor = str(row.get("Código Honorario", row.get("Codigo Honorario", "")) or "").strip()
    factura = str(row["Factura"]).strip()
    reglas = rules_from_detail(row["Detalle"])

    if invalid_parent(parent):
        return False, ""
    if reglas & HARD_BLOCKING_RULES:
        return False, ""
    if exact_block_present(f2_corr, factura, parent, honor) and pdf_mentions_pair(pdf_text_fn, factura, parent, honor):
        return True, parent
    return False, ""


def try_resolve_ambiguous(
    row: pd.Series,
    f2_corr: pd.DataFrame,
    f2_orig: pd.DataFrame,
    f2_reac: pd.DataFrame,
    pdf_text_fn,
) -> tuple[bool, str]:
    honor = str(row.get("Código Honorario", row.get("Codigo Honorario", "")) or "").strip()
    factura = str(row["Factura"]).strip()
    candidates = candidate_parents_from_detail(row["Detalle"])
    if not candidates:
        return False, ""

    viable = []
    for p in candidates:
        if invalid_parent(p):
            continue
        if exact_block_present(f2_corr, factura, p, honor) and pdf_mentions_pair(pdf_text_fn, factura, p, honor):
            viable.append(p)
            continue
        if original_parent_row(f2_orig, factura, p) is not None and pdf_mentions_pair(pdf_text_fn, factura, p, honor):
            viable.append(p)

    viable = list(dict.fromkeys(viable))
    if len(viable) == 1:
        return True, viable[0]
    return False, ""


def write_furips2_txt(df: pd.DataFrame, out_path: Path):
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        for _, r in df.iterrows():
            row = [
                str(r["factura"]),
                str(r["consec"]),
                str(r["tipo"]),
                str(r["codigo"]),
                str(r["descripcion"]),
                str(r["cantidad"]),
                str(r["vu"]),
                str(r["vtf"]),
                str(r["vtr"]),
            ]
            f.write(",".join(row) + "\n")


def _replace_sheet(wb: openpyxl.Workbook, sheet_name: str, rows: list[list[Any]]):
    if sheet_name in wb.sheetnames:
        idx = wb.sheetnames.index(sheet_name)
        del wb[sheet_name]
        ws = wb.create_sheet(sheet_name, idx)
    else:
        ws = wb.create_sheet(sheet_name)

    for row in rows:
        ws.append(list(row))


def _build_final_resultado_glosas(work: pd.DataFrame) -> pd.DataFrame:
    final_df = work.copy()
    if "Padre Usado Post2108_v2" in final_df.columns and "Código Padre" in final_df.columns:
        mask = final_df["Padre Usado Post2108_v2"].astype(str).str.strip() != ""
        final_df.loc[mask, "Código Padre"] = final_df.loc[mask, "Padre Usado Post2108_v2"]
    if "Estado Post2108_v2" in final_df.columns:
        final_df["Estado"] = final_df["Estado Post2108_v2"]
    if "Detalle Post2108_v2" in final_df.columns:
        final_df["Detalle"] = final_df["Detalle Post2108_v2"]

    keep_cols = [
        col for col in [
            "Fila Excel",
            "Factura",
            "Código Glosa",
            "Código Padre",
            "Código Honorario",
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
        padre_usado = row.get("Padre Usado", row.get("Código Padre", ""))
        honorario = row.get("Código Honorario", "")
        estado_original = row.get("Estado Original", "")
        estado_nuevo = row.get("Estado Nuevo", "")
        accion = row.get("Accion", "")

        if estado_original or estado_nuevo:
            rows.append({
                "Factura": factura,
                "Campo": "Estado 2108",
                "Valor Anterior": estado_original,
                "Valor Nuevo": estado_nuevo,
                "Motivo": f"{accion} | Padre {padre_original}->{padre_usado} | Honorario {honorario}",
            })

        if padre_original and padre_usado and str(padre_original) != str(padre_usado):
            rows.append({
                "Factura": factura,
                "Campo": "Código Padre",
                "Valor Anterior": padre_original,
                "Valor Nuevo": padre_usado,
                "Motivo": accion,
            })

    out = pd.DataFrame(rows, columns=["Factura", "Campo", "Valor Anterior", "Valor Nuevo", "Motivo"])
    return out.drop_duplicates().reset_index(drop=True)


def _build_errores_validacion_df(final_df: pd.DataFrame) -> pd.DataFrame:
    pendientes = final_df[final_df["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME"].copy()
    if pendientes.empty:
        return pd.DataFrame(columns=["Fila", "Factura", "Campo", "Valor", "Mensaje", "Severidad"])

    out = pd.DataFrame({
        "Fila": pendientes["Fila Excel"],
        "Factura": pendientes["Factura"],
        "Campo": "Validación Post2108_v2",
        "Valor": pendientes["Código Glosa"],
        "Mensaje": "[" + pendientes["Estado"].astype(str) + "] " + pendientes["Detalle"].astype(str),
        "Severidad": "ERROR",
    })
    return out.reset_index(drop=True)


def write_pending_reports(final_df: pd.DataFrame, out_csv: Path, out_xlsx: Path):
    pendientes = final_df[final_df["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME"].copy()
    pendientes = pendientes[["Factura", "Fila Excel", "Código Padre", "Código Honorario", "Detalle"]].copy()
    pendientes.columns = ["Factura", "Fila", "Padre", "Honorario", "Causa"]
    pendientes = pendientes.sort_values(["Factura", "Fila"]).reset_index(drop=True)
    pendientes.to_csv(out_csv, index=False, encoding="utf-8-sig")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pendientes"
    ws.append(list(pendientes.columns))
    for row in pendientes.itertuples(index=False, name=None):
        ws.append(list(row))
    wb.save(out_xlsx)


def write_report(
    wb: openpyxl.Workbook,
    work: pd.DataFrame,
    changes_df: pd.DataFrame,
    out_xlsx: Path,
    generated_file: str,
):
    final_df = _build_final_resultado_glosas(work)
    resumen_rows = _build_resumen_rows(final_df, changes_df, generated_file)
    correcciones_df = _build_correcciones_df(changes_df)
    errores_df = _build_errores_validacion_df(final_df)

    _replace_sheet(wb, "Resumen", resumen_rows)
    _replace_sheet(wb, "Resultado Glosas", [list(final_df.columns)] + final_df.fillna("").values.tolist())
    _replace_sheet(wb, "Correcciones", [list(correcciones_df.columns)] + correcciones_df.fillna("").values.tolist())
    _replace_sheet(wb, "Errores Validación", [list(errores_df.columns)] + errores_df.fillna("").values.tolist())

    if "Resultado Glosas Post2108_v2" in wb.sheetnames:
        del wb["Resultado Glosas Post2108_v2"]
    ws = wb.create_sheet("Resultado Glosas Post2108_v2")
    ws.append(list(work.columns))
    for row in work.fillna("").itertuples(index=False, name=None):
        ws.append(list(row))

    if "Cambios Post2108_v2" in wb.sheetnames:
        del wb["Cambios Post2108_v2"]
    ws2 = wb.create_sheet("Cambios Post2108_v2")
    if len(changes_df):
        ws2.append(list(changes_df.columns))
        for row in changes_df.fillna("").itertuples(index=False, name=None):
            ws2.append(list(row))
    else:
        ws2.append(["mensaje"])
        ws2.append(["No hubo cambios en esta ejecucion."])

    wb.save(out_xlsx)


def reforzar_post_2108_v2(
    report_path: str,
    furips2_corr_path: str,
    furips2_orig_path: str,
    furips2_reac_path: str,
    facturas_zip_path: str,
    out_report_path: str,
    out_csv_path: str,
    out_furips2_path: str,
    out_pending_csv_path: str | None = None,
    out_pending_xlsx_path: str | None = None,
    mode: str = "agresivo",
    log_fn=None,
) -> Dict[str, Any]:
    def _log(msg: str):
        if log_fn:
            log_fn(msg)

    if mode not in {"conservador", "agresivo"}:
        raise ValueError("mode debe ser 'conservador' o 'agresivo'")

    report = Path(report_path)
    f2_corr_p = Path(furips2_corr_path)
    f2_orig_p = Path(furips2_orig_path)
    f2_reac_p = Path(furips2_reac_path)
    zip_p = Path(facturas_zip_path)
    out_report = Path(out_report_path)
    out_csv = Path(out_csv_path)
    out_furips2 = Path(out_furips2_path)
    out_pending_csv = Path(out_pending_csv_path) if out_pending_csv_path else out_csv.with_name("pendientes_post2108_v2.csv")
    out_pending_xlsx = Path(out_pending_xlsx_path) if out_pending_xlsx_path else out_report.with_name(out_report.stem + "_pendientes.xlsx")

    for p in [report, f2_corr_p, f2_orig_p, f2_reac_p, zip_p]:
        if not p.exists():
            raise FileNotFoundError(f"No existe el archivo requerido: {p}")

    out_report.parent.mkdir(parents=True, exist_ok=True)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_furips2.parent.mkdir(parents=True, exist_ok=True)

    wb, df = load_resultado_glosas(report)
    col_glosa = _pick_col(df, "Código Glosa", "Codigo Glosa")
    col_padre = _pick_col(df, "Código Padre", "Codigo Padre")
    col_honor = _pick_col(df, "Código Honorario", "Codigo Honorario")
    col_fila_excel = _pick_col(df, "Fila Excel")
    f2_corr = load_furips2(f2_corr_p)
    f2_orig = load_furips2(f2_orig_p)
    f2_reac = load_furips2(f2_reac_p)

    with zipfile.ZipFile(zip_p) as zf:
        pdf_map = invoice_to_pdf_name_map(zf)
        pdf_text_fn = make_pdf_text_reader(zf, pdf_map)

        work = df.copy()
        work["Estado Post2108_v2"] = work["Estado"]
        work["Accion Post2108_v2"] = ""
        work["Padre Usado Post2108_v2"] = work[col_padre]
        work["Detalle Post2108_v2"] = work["Detalle"]

        changes = []
        injected_blocks = []

        mask_2108 = work[col_glosa].astype(str).str.strip() == "2108"
        mask_nonfirm = work["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME"

        for idx, row in work[mask_2108 & mask_nonfirm].iterrows():
            estado = str(row["Estado"]).strip()
            factura = str(row["Factura"]).strip()
            parent = str(row[col_padre] or "").strip()
            honor = str(row[col_honor] or "").strip()
            reglas = rules_from_detail(row["Detalle"])

            ok, parent_used = try_promote_exact(row, f2_corr, pdf_text_fn)
            if ok:
                work.at[idx, "Estado Post2108_v2"] = "SUBSANADO_FIRME"
                work.at[idx, "Accion Post2108_v2"] = "PROMOVER_BLOQUE_EXACTO"
                work.at[idx, "Padre Usado Post2108_v2"] = parent_used
                work.at[idx, "Detalle Post2108_v2"] = (
                    f"{row['Detalle']} | Post2108_v2: bloque exacto {parent_used}->{honor} ya presente en FURIPS2 corregido y soportado por la factura fisica."
                )
                changes.append({
                    "Fila Excel": row[col_fila_excel],
                    "Factura": factura,
                    "Padre Original": parent,
                    "Padre Usado": parent_used,
                    "Código Honorario": honor,
                    "Estado Original": estado,
                    "Estado Nuevo": "SUBSANADO_FIRME",
                    "Accion": "PROMOVER_BLOQUE_EXACTO",
                })
                continue

            if "AMBIGUO_ENTRE_BLOQUES" in reglas:
                resolved, parent_used = try_resolve_ambiguous(row, f2_corr, f2_orig, f2_reac, pdf_text_fn)
                if resolved:
                    if mode == "agresivo" and not exact_block_present(f2_corr, factura, parent_used, honor):
                        f2_corr, inserted = insert_min_block(f2_corr, f2_orig, f2_reac, factura, parent_used, honor)
                        if inserted:
                            injected_blocks.append({
                                "Factura": factura,
                                "Código Padre": parent_used,
                                "Código Honorario": honor,
                                "Accion": "INYECTAR_BLOQUE_MINIMO_DESAMBIGUADO",
                            })
                    if exact_block_present(f2_corr, factura, parent_used, honor) and pdf_mentions_pair(pdf_text_fn, factura, parent_used, honor):
                        work.at[idx, "Estado Post2108_v2"] = "SUBSANADO_FIRME"
                        work.at[idx, "Accion Post2108_v2"] = "PROMOVER_AMBIGUO_RESUELTO"
                        work.at[idx, "Padre Usado Post2108_v2"] = parent_used
                        work.at[idx, "Detalle Post2108_v2"] = (
                            f"{row['Detalle']} | Post2108_v2: se resolvio la ambiguedad a favor de {parent_used} porque fue el unico candidato compatible con fisico + bloque."
                        )
                        changes.append({
                            "Fila Excel": row[col_fila_excel],
                            "Factura": factura,
                            "Padre Original": parent,
                            "Padre Usado": parent_used,
                            "Código Honorario": honor,
                            "Estado Original": estado,
                            "Estado Nuevo": "SUBSANADO_FIRME",
                            "Accion": "PROMOVER_AMBIGUO_RESUELTO",
                        })
                        continue

            if mode == "agresivo" and estado == "NO_SUBSANADO":
                if invalid_parent(parent):
                    continue
                if reglas & HARD_BLOCKING_RULES:
                    continue
                if original_parent_row(f2_orig, factura, parent) is None:
                    continue
                if not pdf_mentions_pair(pdf_text_fn, factura, parent, honor):
                    continue

                f2_corr, inserted = insert_min_block(f2_corr, f2_orig, f2_reac, factura, parent, honor)
                if inserted:
                    injected_blocks.append({
                        "Factura": factura,
                        "Código Padre": parent,
                        "Código Honorario": honor,
                        "Accion": "INYECTAR_BLOQUE_MINIMO",
                    })

        for idx, row in work[mask_2108 & mask_nonfirm].iterrows():
            if str(work.at[idx, "Estado Post2108_v2"]).strip() == "SUBSANADO_FIRME":
                continue

            factura = str(row["Factura"]).strip()
            parent = str(work.at[idx, "Padre Usado Post2108_v2"] or row[col_padre] or "").strip()
            honor = str(row[col_honor] or "").strip()
            reglas = rules_from_detail(row["Detalle"])

            if invalid_parent(parent):
                continue
            if reglas & HARD_BLOCKING_RULES:
                continue

            if exact_block_present(f2_corr, factura, parent, honor) and pdf_mentions_pair(pdf_text_fn, factura, parent, honor):
                work.at[idx, "Estado Post2108_v2"] = "SUBSANADO_FIRME"
                if not work.at[idx, "Accion Post2108_v2"]:
                    work.at[idx, "Accion Post2108_v2"] = "PROMOVER_POST_INYECCION"
                work.at[idx, "Padre Usado Post2108_v2"] = parent
                work.at[idx, "Detalle Post2108_v2"] = (
                    f"{row['Detalle']} | Post2108_v2: el bloque {parent}->{honor} quedo cerrado y contiguo despues del refuerzo con FURIPS original."
                )
                changes.append({
                    "Fila Excel": row[col_fila_excel],
                    "Factura": factura,
                    "Padre Original": row[col_padre],
                    "Padre Usado": parent,
                    "Código Honorario": honor,
                    "Estado Original": row["Estado"],
                    "Estado Nuevo": "SUBSANADO_FIRME",
                    "Accion": work.at[idx, "Accion Post2108_v2"],
                })

    changes_df = pd.DataFrame(changes).drop_duplicates()
    injected_df = pd.DataFrame(injected_blocks).drop_duplicates()
    if len(injected_df):
        changes_df = pd.concat([changes_df, injected_df], ignore_index=True, sort=False)

    write_report(wb, work, changes_df, out_report, out_furips2.name)
    changes_df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    write_furips2_txt(f2_corr, out_furips2)
    final_df = _build_final_resultado_glosas(work)
    write_pending_reports(final_df, out_pending_csv, out_pending_xlsx)

    total_2108 = int((df[col_glosa].astype(str).str.strip() == "2108").sum())
    before_nonfirm = int(((df[col_glosa].astype(str).str.strip() == "2108") & (df["Estado"].astype(str) != "SUBSANADO_FIRME")).sum())
    after_nonfirm = int(((work[col_glosa].astype(str).str.strip() == "2108") & (work["Estado Post2108_v2"].astype(str) != "SUBSANADO_FIRME")).sum())

    summary = {
        "mode": mode,
        "total_2108": total_2108,
        "no_firmes_antes": before_nonfirm,
        "no_firmes_despues": after_nonfirm,
        "reducidas": before_nonfirm - after_nonfirm,
        "reporte_post": str(out_report),
        "csv_cambios": str(out_csv),
        "furips2_post": str(out_furips2),
        "pendientes_post_csv": str(out_pending_csv),
        "pendientes_post_xlsx": str(out_pending_xlsx),
    }

    _log(
        "[POST2108_v2] Modo="
        + str(mode)
        + f" | 2108 total={total_2108} | no firmes antes={before_nonfirm} | despues={after_nonfirm} | reducidas={before_nonfirm - after_nonfirm}"
    )

    return summary
