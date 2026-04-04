#!/usr/bin/env python3
"""
Post-procesador 2108 v2
- Usa reporte Excel del pipeline
- Usa FURIPS2 corregido
- Usa FURIPS2 original (antes de normalizar)
- Usa FURIPS2 reacondicionado como apoyo de contexto
- Usa ZIP de facturas PDF

Modos:
- conservador: solo promueve si el bloque exacto ya existe en FURIPS2 corregido
- agresivo: además inserta un bloque mínimo padre->cirujano cuando:
    * la glosa es 2108 y NO_SUBSANADO
    * el padre es válido
    * el original contiene el procedimiento padre con valor > 0
    * la factura física menciona el mismo par padre/honorario
    * no hay reglas duras que obliguen a abortar
Luego reevalúa y promueve a SUBSANADO_FIRME.
"""

from __future__ import annotations

import argparse
import io
import re
import zipfile
from functools import lru_cache
from pathlib import Path

import openpyxl
import pandas as pd
from pypdf import PdfReader


COMPONENT_CODES = {
    "39201", "39202", "39121", "39111", "39304", "39108", "39105", "39103",
    "39107", "39112", "39124", "39215", "39303", "39211", "39212", "39305",
    "39118", "39123", "39125", "39216", "39214", "39207", "39302", "39110",
    "39106", "39126", "39113"
}

HARD_BLOCKING_RULES = {
    "BLOQUEAR_PADRE_VACIO",
    "NO_RECONSTRUIR_SI_EL_FISICO_LO_NIEGA",
}

SOFT_BLOCKING_RULES = {
    "AMBIGUO_ENTRE_BLOQUES",
}


def load_resultado_glosas(report_path: Path) -> tuple[openpyxl.Workbook, pd.DataFrame]:
    wb = openpyxl.load_workbook(report_path)
    ws = wb["Resultado Glosas"]
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    data = list(ws.iter_rows(min_row=2, values_only=True))
    df = pd.DataFrame(data, columns=headers)
    df["Código Glosa"] = df["Código Glosa"].astype(str).str.strip()
    df["Factura"] = df["Factura"].astype(str).str.strip()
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
    for c in ["cantidad", "vu", "vtf", "vtr"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["factura"] = df["factura"].astype(str).str.strip()
    df["codigo"] = df["codigo"].astype(str).str.strip()
    df["descripcion"] = df["descripcion"].astype(str)
    return df


def invoice_to_pdf_name_map(zf: zipfile.ZipFile) -> dict[str, str]:
    out = {}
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
        (f2_original["factura"] == str(invoice).strip()) &
        (f2_original["codigo"] == str(parent).strip()) &
        (f2_original["vtr"] > 0)
    ]
    if len(sub) == 0:
        return None
    return sub.sort_values(["vtr", "consec"], ascending=[False, True]).iloc[0]


def choose_parent_description(invoice: str, parent: str, orig_row, f2_reac: pd.DataFrame) -> str:
    # Prefer original procedure description
    if orig_row is not None:
        desc = str(orig_row["descripcion"] or "").strip()
        if desc and "HONORARIOS" not in desc.upper():
            return desc[:100]

    # Fallback to any reacondicionado line with same parent code
    sub = f2_reac[
        (f2_reac["factura"] == str(invoice).strip()) &
        (f2_reac["codigo"] == str(parent).strip())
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


def try_promote_exact(
    row: pd.Series,
    f2_corr: pd.DataFrame,
    pdf_text_fn,
) -> tuple[bool, str]:
    parent = str(row["Código Padre"] or "").strip()
    honor = str(row["Código Honorario"] or "").strip()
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
    honor = str(row["Código Honorario"] or "").strip()
    factura = str(row["Factura"]).strip()
    candidates = candidate_parents_from_detail(row["Detalle"])
    if not candidates:
        return False, ""

    viable = []
    for p in candidates:
        if invalid_parent(p):
            continue
        # Prefer exact block already visible
        if exact_block_present(f2_corr, factura, p, honor) and pdf_mentions_pair(pdf_text_fn, factura, p, honor):
            viable.append(p)
            continue
        # Or candidate exists as procedure in original/reac and is explicitly visible in physical
        if original_parent_row(f2_orig, factura, p) is not None and pdf_mentions_pair(pdf_text_fn, factura, p, honor):
            # do not append yet if there are many; still counts as viable signal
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


def write_report(wb: openpyxl.Workbook, out_df: pd.DataFrame, changes_df: pd.DataFrame, out_xlsx: Path):
    if "Resultado Glosas Post2108_v2" in wb.sheetnames:
        del wb["Resultado Glosas Post2108_v2"]
    ws = wb.create_sheet("Resultado Glosas Post2108_v2")
    ws.append(list(out_df.columns))
    for row in out_df.itertuples(index=False, name=None):
        ws.append(list(row))

    if "Cambios Post2108_v2" in wb.sheetnames:
        del wb["Cambios Post2108_v2"]
    ws2 = wb.create_sheet("Cambios Post2108_v2")
    if len(changes_df):
        ws2.append(list(changes_df.columns))
        for row in changes_df.itertuples(index=False, name=None):
            ws2.append(list(row))
    else:
        ws2.append(["mensaje"])
        ws2.append(["No hubo cambios en esta ejecución."])

    wb.save(out_xlsx)


def parse_args():
    p = argparse.ArgumentParser(description="Refuerza glosas 2108 usando FURIPS original + corregido + facturas.")
    p.add_argument("--report", required=True, help="Reporte Excel generado por el pipeline")
    p.add_argument("--furips2-corr", required=True, help="FURIPS2 corregido del pipeline")
    p.add_argument("--furips2-orig", required=True, help="FURIPS2 original antes de normalizar")
    p.add_argument("--furips2-reac", required=True, help="FURIPS2 reacondicionado")
    p.add_argument("--facturas-zip", required=True, help="ZIP de facturas PDF")
    p.add_argument("--out-report", required=True, help="Reporte Excel de salida")
    p.add_argument("--out-csv", required=True, help="CSV con cambios")
    p.add_argument("--out-furips2", required=True, help="FURIPS2 corregido parcheado")
    p.add_argument("--mode", choices=["conservador", "agresivo"], default="agresivo")
    return p.parse_args()


def main():
    args = parse_args()

    report_path = Path(args.report)
    furips2_corr_path = Path(args.furips2_corr)
    furips2_orig_path = Path(args.furips2_orig)
    furips2_reac_path = Path(args.furips2_reac)
    facturas_zip_path = Path(args.facturas_zip)
    out_report = Path(args.out_report)
    out_csv = Path(args.out_csv)
    out_furips2 = Path(args.out_furips2)

    wb, df = load_resultado_glosas(report_path)
    f2_corr = load_furips2(furips2_corr_path)
    f2_orig = load_furips2(furips2_orig_path)
    f2_reac = load_furips2(furips2_reac_path)

    zf = zipfile.ZipFile(facturas_zip_path)
    pdf_map = invoice_to_pdf_name_map(zf)
    pdf_text_fn = make_pdf_text_reader(zf, pdf_map)

    work = df.copy()
    work["Estado Post2108_v2"] = work["Estado"]
    work["Accion Post2108_v2"] = ""
    work["Padre Usado Post2108_v2"] = work["Código Padre"]
    work["Detalle Post2108_v2"] = work["Detalle"]

    changes = []
    injected_blocks = []

    mask_2108 = work["Código Glosa"].astype(str).str.strip() == "2108"
    mask_nonfirm = work["Estado"].astype(str).str.strip() != "SUBSANADO_FIRME"

    # Primera pasada: intentar resolver ambigüedades simples y/o inyectar bloque mínimo
    for idx, row in work[mask_2108 & mask_nonfirm].iterrows():
        estado = str(row["Estado"]).strip()
        factura = str(row["Factura"]).strip()
        parent = str(row["Código Padre"] or "").strip()
        honor = str(row["Código Honorario"] or "").strip()
        reglas = rules_from_detail(row["Detalle"])

        # 1) Si ya existe bloque exacto, promover
        ok, parent_used = try_promote_exact(row, f2_corr, pdf_text_fn)
        if ok:
            work.at[idx, "Estado Post2108_v2"] = "SUBSANADO_FIRME"
            work.at[idx, "Accion Post2108_v2"] = "PROMOVER_BLOQUE_EXACTO"
            work.at[idx, "Padre Usado Post2108_v2"] = parent_used
            work.at[idx, "Detalle Post2108_v2"] = (
                f"{row['Detalle']} | Post2108_v2: bloque exacto {parent_used}->{honor} "
                f"ya presente en FURIPS2 corregido y soportado por la factura física."
            )
            changes.append({
                "Fila Excel": row["Fila Excel"],
                "Factura": factura,
                "Padre Original": parent,
                "Padre Usado": parent_used,
                "Código Honorario": honor,
                "Estado Original": estado,
                "Estado Nuevo": "SUBSANADO_FIRME",
                "Accion": "PROMOVER_BLOQUE_EXACTO",
            })
            continue

        # 2) Resolver ambigüedad simple por candidato único
        if "AMBIGUO_ENTRE_BLOQUES" in reglas:
            resolved, parent_used = try_resolve_ambiguous(row, f2_corr, f2_orig, f2_reac, pdf_text_fn)
            if resolved:
                # si el bloque aún no está en corregido y estamos en agresivo, intentar inyectarlo
                if args.mode == "agresivo" and not exact_block_present(f2_corr, factura, parent_used, honor):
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
                        f"{row['Detalle']} | Post2108_v2: se resolvió la ambigüedad a favor de "
                        f"{parent_used} porque fue el único candidato compatible con físico + bloque."
                    )
                    changes.append({
                        "Fila Excel": row["Fila Excel"],
                        "Factura": factura,
                        "Padre Original": parent,
                        "Padre Usado": parent_used,
                        "Código Honorario": honor,
                        "Estado Original": estado,
                        "Estado Nuevo": "SUBSANADO_FIRME",
                        "Accion": "PROMOVER_AMBIGUO_RESUELTO",
                    })
                    continue

        # 3) En modo agresivo, intentar inyectar bloque mínimo para NO_SUBSANADO
        if args.mode == "agresivo" and estado == "NO_SUBSANADO":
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

    # Segunda pasada: re-promover lo que haya quedado exacto después de inyección
    for idx, row in work[mask_2108 & mask_nonfirm].iterrows():
        if str(work.at[idx, "Estado Post2108_v2"]).strip() == "SUBSANADO_FIRME":
            continue

        factura = str(row["Factura"]).strip()
        parent = str(work.at[idx, "Padre Usado Post2108_v2"] or row["Código Padre"] or "").strip()
        honor = str(row["Código Honorario"] or "").strip()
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
                f"{row['Detalle']} | Post2108_v2: el bloque {parent}->{honor} quedó "
                f"cerrado y contiguo después del refuerzo con FURIPS original."
            )
            changes.append({
                "Fila Excel": row["Fila Excel"],
                "Factura": factura,
                "Padre Original": row["Código Padre"],
                "Padre Usado": parent,
                "Código Honorario": honor,
                "Estado Original": row["Estado"],
                "Estado Nuevo": "SUBSANADO_FIRME",
                "Accion": work.at[idx, "Accion Post2108_v2"],
            })

    # Salidas
    changes_df = pd.DataFrame(changes).drop_duplicates()
    injected_df = pd.DataFrame(injected_blocks).drop_duplicates()

    if len(injected_df):
        changes_df = pd.concat([changes_df, injected_df], ignore_index=True, sort=False)

    write_report(wb, work, changes_df, out_report)
    changes_df.to_csv(out_csv, index=False, encoding="utf-8-sig")
    write_furips2_txt(f2_corr, out_furips2)

    total_2108 = int((df["Código Glosa"].astype(str).str.strip() == "2108").sum())
    before_nonfirm = int(((df["Código Glosa"].astype(str).str.strip() == "2108") & (df["Estado"].astype(str) != "SUBSANADO_FIRME")).sum())
    after_nonfirm = int(((work["Código Glosa"].astype(str).str.strip() == "2108") & (work["Estado Post2108_v2"].astype(str) != "SUBSANADO_FIRME")).sum())

    print(f"Modo: {args.mode}")
    print(f"Glosas 2108 totales: {total_2108}")
    print(f"No firmes antes: {before_nonfirm}")
    print(f"No firmes después: {after_nonfirm}")
    print(f"Reducidas: {before_nonfirm - after_nonfirm}")
    print(f"Reporte: {out_report}")
    print(f"CSV cambios: {out_csv}")
    print(f"FURIPS2 parcheado: {out_furips2}")


if __name__ == "__main__":
    main()
