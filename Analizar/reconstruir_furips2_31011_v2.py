#!/usr/bin/env python3
"""
Reconstruye un FURIPS2 glosado a partir de:
- Excel ADRES (hojas Hoja1 y Hoja2)
- FURIPS2 original

Esta implementación reproduce la lógica usada para el paquete 31011:
- Glosa total => copiar factura completa
- Glosa parcial => reconstruir desde filas glosadas de Hoja1
- Matching por factura/código/descripción/valor
- Cap por ocurrencias reales del FURIPS2
- Parciales cuando Valor Glosado < Valor Reclamado
- Reglas especiales:
    * 2110 => reclasificación de tipo
    * 3112 + 4404 => deduplicar por ocurrencia real
    * 3101 + 3201 => máximo conteo, no suma
    * 4308 exacta coexistente con parcial => la exacta puede ser duplicada
- Ajuste final a enteros por factura, preservando el total al peso
"""

from __future__ import annotations

import argparse
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Optional

import openpyxl
import pandas as pd


def norm_text(s: object) -> str:
    s = "" if s is None else str(s).upper()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def gl_code(x: object) -> str:
    if x is None:
        return ""
    m = re.match(r"^\s*(\d{4})", str(x))
    return m.group(1) if m else ""


def format_num(x: float) -> str:
    x = float(x)
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".")


def tipo_from_excel(tipo_elemento: object, desc_norm: str = "") -> str:
    t = norm_text(tipo_elemento)
    d = desc_norm or ""
    if "PROCED" in t:
        return "2"
    if "MEDIC" in t:
        return "1"
    if "TRASLADO" in t:
        return "4"
    if "MATERIAL DE OSTEOSINTESIS" in t:
        return "7"
    if "DISPOSITIVOS" in t:
        return "6"
    if "GLUCOMETRIA" in d:
        return "8"
    return "6"


def load_excel(excel_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    wb = openpyxl.load_workbook(excel_path, data_only=True)
    ws1 = wb["Hoja1"]
    ws2 = wb["Hoja2"]

    h1 = [c.value for c in next(ws1.iter_rows(min_row=1, max_row=1))]
    h2 = [c.value for c in next(ws2.iter_rows(min_row=1, max_row=1))]

    df1 = pd.DataFrame(list(ws1.iter_rows(min_row=2, values_only=True)), columns=h1)
    df2 = pd.DataFrame(list(ws2.iter_rows(min_row=2, values_only=True)), columns=h2)

    for c in ["Cantidad Reclamado", "Valor Reclamado", "Cantidad Aprobada", "Valor Aprobado", "Valor Glosado"]:
        if c in df1.columns:
            df1[c] = pd.to_numeric(df1[c], errors="coerce").fillna(0)

    for c in ["Valor Reclamado", "Valor Aprobado", "Valor Glosado"]:
        if c in df2.columns:
            df2[c] = pd.to_numeric(df2[c], errors="coerce").fillna(0)

    return df1, df2


def load_furips2(furips2_path: Path) -> pd.DataFrame:
    rows = []
    with open(furips2_path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            rows.append(line.rstrip("\n\r").split(","))

    df = pd.DataFrame(rows, columns=["factura", "consec", "tipo", "codigo", "descripcion", "cantidad", "vu", "vtf", "vtr"])
    for c in ["cantidad", "vu", "vtf", "vtr"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    df["codigo_norm"] = df["codigo"].fillna("").astype(str).str.strip().str.upper()
    df["desc_norm"] = df["descripcion"].map(norm_text)
    df["orig_idx"] = range(len(df))
    return df


def classify_invoice(row: pd.Series) -> str:
    if abs(float(row["Valor Aprobado"])) < 0.5:
        return "GLOSA_TOTAL"
    if float(row["Valor Aprobado"]) + 0.5 < float(row["Valor Reclamado"]):
        return "GLOSA_PARCIAL"
    return "SIN_GLOSA"


def choose_candidates(
    invoice_df: pd.DataFrame,
    used_idxs: set[int],
    code_norm: str,
    desc_norm: str,
    value: Optional[float] = None,
    min_value: Optional[float] = None,
) -> pd.DataFrame:
    sub = invoice_df[~invoice_df["orig_idx"].isin(used_idxs)].copy()

    if value is not None:
        sub = sub[sub["vtr"].round(2) == round(float(value), 2)]
    if min_value is not None:
        sub = sub[sub["vtr"] >= float(min_value)]

    code_matched = False
    if code_norm:
        s2 = sub[sub["codigo_norm"] == code_norm]
        if len(s2):
            sub = s2
            code_matched = True

    s2 = sub[sub["desc_norm"] == desc_norm]
    if len(s2):
        sub = s2
    elif desc_norm and not code_matched:
        contains = sub[sub["desc_norm"].str.contains(re.escape(desc_norm), na=False)]
        if len(contains):
            sub = contains
        else:
            contains2 = sub[sub["desc_norm"].apply(lambda x: desc_norm in x if isinstance(x, str) else False)]
            if len(contains2):
                sub = contains2

    return sub.sort_values("orig_idx").copy()


def reclasify_2110(base_row: pd.Series, excel_row: pd.Series) -> pd.Series:
    out = base_row.copy()
    dn = norm_text(excel_row.get("Descripción Elemento", ""))
    if any(k in dn for k in ["TORNILLO", "PLACA", "CLAVO", "PIN KIRSCHNER", "OSTEOSINTESIS", "WIRE", "HTA NANO"]):
        out["tipo"] = "7"
    else:
        out["tipo"] = "6"
    return out


def make_partial_line(base_row: pd.Series, excel_row: pd.Series) -> pd.Series:
    out = base_row.copy()

    vg = float(excel_row["Valor Glosado"])
    vu = float(base_row["vu"])
    qty_orig = int(round(float(base_row["cantidad"])))
    qty = 1
    new_vu = vg

    if vu > 0 and abs(vg / vu - round(vg / vu)) < 1e-9:
        q = int(round(vg / vu))
        if q >= 1:
            qty = q
            new_vu = vu

    if qty_orig > 0 and qty > qty_orig and vu > 0:
        qty = 1
        new_vu = vg

    out["cantidad"] = format_num(qty)
    out["vu"] = format_num(new_vu)
    out["vtf"] = format_num(vg)
    out["vtr"] = format_num(vg)

    if str(excel_row.get("glosa_code", "")) == "2110":
        out = reclasify_2110(out, excel_row)

    return out


def make_synthetic_line(invoice_df: pd.DataFrame, excel_row: pd.Series) -> pd.Series:
    first = invoice_df.iloc[0]
    vg = float(excel_row["Valor Glosado"])
    return pd.Series(
        {
            "factura": first["factura"],
            "consec": first["consec"],
            "tipo": tipo_from_excel(excel_row.get("Tipo Elemento", ""), excel_row.get("desc_norm", "")),
            "codigo": str(excel_row.get("Cod Elemento") or ""),
            "descripcion": str(excel_row.get("Descripción Elemento") or "")[:100],
            "cantidad": "1",
            "vu": format_num(vg),
            "vtf": format_num(vg),
            "vtr": format_num(vg),
            "codigo_norm": str(excel_row.get("cod_norm") or ""),
            "desc_norm": str(excel_row.get("desc_norm") or ""),
            "orig_idx": -1,
        }
    )


def append_line(output_rows: list[list[str]], audit_rows: list[dict], line: pd.Series, invoice: str, rule: str, excel_row: Optional[pd.Series]) -> None:
    output_rows.append(
        [
            str(line["factura"]),
            str(line["consec"]),
            str(line["tipo"]),
            str(line["codigo"]),
            str(line["descripcion"]),
            str(line["cantidad"]),
            str(line["vu"]),
            str(line["vtf"]),
            str(line["vtr"]),
        ]
    )
    audit_rows.append(
        {
            "factura": invoice,
            "rule": rule,
            "orig_idx": int(line["orig_idx"]) if str(line["orig_idx"]).lstrip("-").isdigit() else None,
            "consec": str(line["consec"]),
            "tipo": str(line["tipo"]),
            "codigo": str(line["codigo"]),
            "descripcion": str(line["descripcion"]),
            "cantidad": str(line["cantidad"]),
            "vu": str(line["vu"]),
            "vtf": str(line["vtf"]),
            "vtr": str(line["vtr"]),
            "excel_glosa_code": "" if excel_row is None else str(excel_row.get("glosa_code", "")),
            "excel_desc": "" if excel_row is None else str(excel_row.get("Descripción Elemento", "")),
            "excel_valor_glosado": "" if excel_row is None else float(excel_row.get("Valor Glosado", 0)),
        }
    )


def reconstruct_base(df1s: pd.DataFrame, df2s: pd.DataFrame, f2: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    invoices = sorted(set(f2["factura"]) & set(df2s["Número de Factura"]))
    output_rows = []
    audit_rows = []

    for inv in invoices:
        invoice_df = f2[f2["factura"] == inv].copy().sort_values("orig_idx")
        clas = df2s.loc[df2s["Número de Factura"] == inv, "clas"].iloc[0]
        used = set()

        if clas == "GLOSA_TOTAL":
            for _, line in invoice_df.iterrows():
                append_line(
                    output_rows,
                    audit_rows,
                    pd.Series(
                        {
                            "factura": line["factura"],
                            "consec": line["consec"],
                            "tipo": line["tipo"],
                            "codigo": line["codigo"],
                            "descripcion": line["descripcion"],
                            "cantidad": format_num(line["cantidad"]),
                            "vu": format_num(line["vu"]),
                            "vtf": format_num(line["vtf"]),
                            "vtr": format_num(line["vtr"]),
                            "orig_idx": line["orig_idx"],
                        }
                    ),
                    inv,
                    "GLOSA_TOTAL_COPY",
                    None,
                )
            continue

        rows = df1s[df1s["Número Factura"] == inv].copy().sort_values("orig_row_id")

        for (desc_norm, code_norm), g0 in rows.groupby(["desc_norm", "cod_norm"], sort=False):
            g0 = g0.sort_values("orig_row_id").copy()

            partial = g0[(g0["Valor Glosado"] > 0) & (g0["Valor Glosado"] + 0.5 < g0["Valor Reclamado"])].copy()
            exact = g0.drop(partial.index).copy()

            for _, erow in partial.iterrows():
                cand = choose_candidates(invoice_df, used, code_norm, desc_norm, min_value=float(erow["Valor Glosado"]))
                if len(cand):
                    base_line = cand.iloc[0]
                    used.add(int(base_line["orig_idx"]))
                    out = make_partial_line(base_line, erow)
                    append_line(output_rows, audit_rows, out, inv, f"PARTIAL_{erow['glosa_code'] or 'PARTIAL'}", erow)
                else:
                    synth = make_synthetic_line(invoice_df, erow)
                    append_line(output_rows, audit_rows, synth, inv, f"SYNTH_PARTIAL_{erow['glosa_code'] or 'PARTIAL'}", erow)

            for val, gx in exact.groupby("Valor Glosado", sort=False):
                gx = gx.sort_values("orig_row_id").copy()
                cand = choose_candidates(invoice_df, used, code_norm, desc_norm, value=float(val))
                avail = len(cand)
                cnt = len(gx)
                codes = Counter(gx["glosa_code"])

                select = min(cnt, avail) if avail > 0 else 0

                if set(codes.keys()) <= {"3101", "3201"} and len(codes) >= 2:
                    select = max(codes.values())
                    if avail > 0:
                        select = min(select, avail)

                if "4308" in codes and any(c != "4308" for c in codes) and len(partial) > 0:
                    non4308_rows = gx[gx["glosa_code"] != "4308"].copy()
                    select = min(len(non4308_rows), avail)
                    gx = non4308_rows

                if select > 0:
                    chosen_excel = gx.head(select).copy()
                    chosen_cand = cand.head(select).copy()

                    for (_, erow), (_, base_line) in zip(chosen_excel.iterrows(), chosen_cand.iterrows()):
                        used.add(int(base_line["orig_idx"]))
                        out = pd.Series(
                            {
                                "factura": base_line["factura"],
                                "consec": base_line["consec"],
                                "tipo": base_line["tipo"],
                                "codigo": base_line["codigo"],
                                "descripcion": base_line["descripcion"],
                                "cantidad": format_num(base_line["cantidad"]),
                                "vu": format_num(base_line["vu"]),
                                "vtf": format_num(base_line["vtf"]),
                                "vtr": format_num(base_line["vtr"]),
                                "orig_idx": base_line["orig_idx"],
                            }
                        )
                        if str(erow["glosa_code"]) == "2110":
                            out = reclasify_2110(out, erow)
                            rule = "RECLASIF_2110"
                        else:
                            rule = f"EXACT_{erow['glosa_code'] or 'EXACT'}"
                        append_line(output_rows, audit_rows, out, inv, rule, erow)

    out_df = pd.DataFrame(output_rows, columns=["factura", "consec", "tipo", "codigo", "descripcion", "cantidad", "vu", "vtf", "vtr"])
    audit_df = pd.DataFrame(audit_rows)
    return out_df, audit_df


def integerize_problem_lines(out_df: pd.DataFrame, df2s: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    adj = out_df.copy()
    for c in ["cantidad", "vu", "vtf", "vtr"]:
        adj[c] = pd.to_numeric(adj[c], errors="coerce")

    is_dec = (
        adj[["vu", "vtf", "vtr"]]
        .apply(lambda col: col.map(lambda x: abs(float(x) - round(float(x))) > 1e-9))
        .any(axis=1)
    )

    problem_invoices = sorted(adj.loc[is_dec, "factura"].dropna().unique().tolist())
    adjustment_records = []

    for inv in problem_invoices:
        sub_idx = adj.index[adj["factura"] == inv].tolist()
        dec_idx = [i for i in sub_idx if bool(is_dec.loc[i])]
        if not dec_idx:
            continue

        target_exact = float(df2s.loc[df2s["Número de Factura"] == inv, "Valor Glosado"].iloc[0])
        target_round = int(math.floor(target_exact + 0.5))
        intsum = float(adj.loc[[i for i in sub_idx if i not in dec_idx], "vtr"].sum())

        floor_vals = [math.floor(float(adj.loc[i, "vtr"])) for i in dec_idx]
        frac_vals = [float(adj.loc[i, "vtr"]) - math.floor(float(adj.loc[i, "vtr"])) for i in dec_idx]
        need = int(round(target_round - intsum - sum(floor_vals)))

        order = sorted(range(len(dec_idx)), key=lambda k: (-frac_vals[k], dec_idx[k]))
        ups = set(order[: max(0, need)])

        for pos, i in enumerate(dec_idx):
            oldv = float(adj.loc[i, "vtr"])
            newv = floor_vals[pos] + (1 if pos in ups else 0)

            for c in ["vu", "vtf", "vtr"]:
                adj.loc[i, c] = newv

            adjustment_records.append(
                {
                    "factura": inv,
                    "line_index": i,
                    "descripcion": adj.loc[i, "descripcion"],
                    "codigo": adj.loc[i, "codigo"],
                    "old_value": oldv,
                    "new_value": int(newv),
                    "rounded_up": "SI" if pos in ups else "NO",
                }
            )

    for c in ["cantidad", "vu", "vtf", "vtr"]:
        adj[c] = adj[c].map(lambda x: str(int(round(float(x)))))

    adj_csv = pd.DataFrame(adjustment_records)
    return adj, adj_csv


def write_txt(df: pd.DataFrame, out_path: Path) -> None:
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


def make_validation(df_out: pd.DataFrame, df2s: pd.DataFrame) -> pd.DataFrame:
    tmp = df_out.copy()
    tmp["vtr_num"] = pd.to_numeric(tmp["vtr"], errors="coerce").fillna(0)
    sum_out = tmp.groupby("factura")["vtr_num"].sum().rename("out_sum").reset_index()

    val = df2s[["Número de Factura", "Valor Glosado", "clas"]].merge(sum_out, left_on="Número de Factura", right_on="factura", how="left")
    val["target_round"] = val["Valor Glosado"].apply(lambda x: int(math.floor(float(x) + 0.5)))
    val["ok_round"] = val["out_sum"] == val["target_round"]
    val["delta_vs_exact"] = val["out_sum"] - val["Valor Glosado"]
    return val


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Reconstruir FURIPS2 glosado desde Excel ADRES + FURIPS2 original")
    p.add_argument("--excel", required=True, help="Ruta al Excel ADRES")
    p.add_argument("--furips2", required=True, help="Ruta al FURIPS2 original (.txt)")
    p.add_argument("--out", required=True, help="Ruta del FURIPS2 final de salida (.txt)")
    p.add_argument("--audit-csv", default="auditoria.csv", help="Ruta CSV de auditoría línea a línea")
    p.add_argument("--validation-csv", default="validacion.csv", help="Ruta CSV de validación por factura")
    p.add_argument("--adjustment-csv", default="ajustes_enteros.csv", help="Ruta CSV de ajustes enteros")
    p.add_argument("--summary-csv", default="resumen_ajustes.csv", help="Ruta CSV resumen de ajustes enteros")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    excel_path = Path(args.excel)
    furips2_path = Path(args.furips2)
    out_path = Path(args.out)
    audit_csv = Path(args.audit_csv)
    validation_csv = Path(args.validation_csv)
    adjustment_csv = Path(args.adjustment_csv)
    summary_csv = Path(args.summary_csv)

    df1, df2 = load_excel(excel_path)
    f2 = load_furips2(furips2_path)

    invoices = set(f2["factura"]) & set(df2["Número de Factura"])
    df2s = df2[df2["Número de Factura"].isin(invoices)].copy()
    df2s["clas"] = df2s.apply(classify_invoice, axis=1)

    df1s = df1[(df1["Número Factura"].isin(invoices)) & (df1["Valor Glosado"] > 0)].copy()
    df1s["glosa_code"] = df1s["Descripción Glosa"].map(gl_code)
    df1s["cod_norm"] = df1s["Cod Elemento"].fillna("").astype(str).str.strip().str.upper()
    df1s["desc_norm"] = df1s["Descripción Elemento"].map(norm_text)
    df1s["orig_row_id"] = range(len(df1s))

    out_df_base, audit_df = reconstruct_base(df1s, df2s, f2)
    out_df_final, adj_df = integerize_problem_lines(out_df_base, df2s)
    val_df = make_validation(out_df_final, df2s)

    write_txt(out_df_final, out_path)
    audit_df.to_csv(audit_csv, index=False, encoding="utf-8-sig")
    val_df.to_csv(validation_csv, index=False, encoding="utf-8-sig")
    adj_df.to_csv(adjustment_csv, index=False, encoding="utf-8-sig")

    if len(adj_df):
        summary = (
            adj_df.groupby("factura")
            .agg(
                lineas_ajustadas=("factura", "size"),
                valores_antes=("old_value", lambda s: ", ".join(sorted({str(v) for v in s}))),
                valores_despues=("new_value", lambda s: ", ".join(sorted({str(int(v)) for v in s}))),
            )
            .reset_index()
        )
    else:
        summary = pd.DataFrame(columns=["factura", "lineas_ajustadas", "valores_antes", "valores_despues"])

    summary.to_csv(summary_csv, index=False, encoding="utf-8-sig")

    ok = int(val_df["ok_round"].sum())
    total = len(val_df)

    print(f"OK facturas: {ok}/{total}")
    print(f"Salida: {out_path}")
    print(f"Auditoria: {audit_csv}")
    print(f"Validacion: {validation_csv}")
    print(f"Ajustes enteros: {adjustment_csv}")
    print(f"Resumen ajustes: {summary_csv}")


if __name__ == "__main__":
    main()
