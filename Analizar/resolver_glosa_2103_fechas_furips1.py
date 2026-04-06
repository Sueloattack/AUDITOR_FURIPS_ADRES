#!/usr/bin/env python3
"""
Resolver glosas 2103 enfocadas solo en corrección de fecha de ingreso/egreso de FURIPS1.

Este módulo:
- Lee el Excel de glosas (Hoja1).
- Filtra glosas 2103.
- Se queda SOLO con las que hablan de fecha de ingreso/egreso.
- Intenta extraer una corrección segura desde la anotación:
    * fecha soporte/físico/HC
    * fecha magnético/FURIPS/formulario
- Devuelve decisiones conservadoras:
    * SUBSANADO_FIRME: cuando hay una fecha soporte explícita y un campo claro
    * REQUIERE_REVISION: cuando la glosa es de ingreso/egreso pero no da fecha suficiente
    * IGNORAR_FUERA_DE_ALCANCE: cuando la glosa 2103 es de evento/póliza/tipo evento/etc.

Opcionalmente puede aplicar los cambios a un archivo CSV de FURIPS1 ya parseado,
si dicho CSV tiene columnas:
- factura
- fecha_ingreso
- fecha_egreso
"""

from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional, List, Dict, Any

import openpyxl
import pandas as pd


MONTHS = {
    "ENERO": 1,
    "FEBRERO": 2,
    "MARZO": 3,
    "ABRIL": 4,
    "MAYO": 5,
    "JUNIO": 6,
    "JULIO": 7,
    "AGOSTO": 8,
    "SEPTIEMBRE": 9,
    "SETIEMBRE": 9,
    "OCTUBRE": 10,
    "NOVIEMBRE": 11,
    "DICIEMBRE": 12,
}


@dataclass
class Decision2103:
    fila_excel: Optional[int]
    factura: str
    estado: str
    campo_objetivo: Optional[str]   # fecha_ingreso | fecha_egreso | ambos | None
    fecha_actual_detectada: Optional[str]
    fecha_nueva: Optional[str]
    motivo: str
    confianza: str
    anotacion: str


def norm_text(s: object) -> str:
    s = "" if s is None else str(s).upper()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_dates_with_pos(text: str) -> list[tuple[int, int, str, str]]:
    t = norm_text(text)
    out: list[tuple[int, int, str, str]] = []

    # YYYY-MM-DD / YYYY MM DD / YYYY/MM/DD
    for m in re.finditer(r"(?<!\d)(20\d{2})[\/\-\s](\d{1,2})[\/\-\s](\d{1,2})(?!\d)", t):
        y, mo, d = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.append((m.start(), m.end(), f"{y:04d}-{mo:02d}-{d:02d}", m.group(0)))

    # DD-MM-YYYY / DD MM YYYY / DD/MM/YYYY
    for m in re.finditer(r"(?<!\d)(\d{1,2})[\/\-\s](\d{1,2})[\/\-\s](20\d{2})(?!\d)", t):
        d, mo, y = map(int, m.groups())
        if 1 <= mo <= 12 and 1 <= d <= 31:
            out.append((m.start(), m.end(), f"{y:04d}-{mo:02d}-{d:02d}", m.group(0)))

    # DD DE MES YYYY
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s+DE\s+([A-Z]+)\s+(20\d{2})(?!\d)", t):
        d = int(m.group(1))
        mo = MONTHS.get(m.group(2))
        y = int(m.group(3))
        if mo and 1 <= d <= 31:
            out.append((m.start(), m.end(), f"{y:04d}-{mo:02d}-{d:02d}", m.group(0)))

    out = sorted(out, key=lambda x: x[0])
    return out


def nearest_date_after(text: str, keyword_patterns: list[str]) -> Optional[str]:
    t = norm_text(text)
    dates = extract_dates_with_pos(t)
    best = None

    for pat in keyword_patterns:
        for m in re.finditer(pat, t):
            pos = m.end()
            for st, en, date_norm, raw in dates:
                if st >= pos:
                    cand = (st - pos, st, date_norm)
                    if best is None or cand < best:
                        best = cand
                    break

    return best[2] if best else None


SUPPORT_KEYWORDS = [
    r"SOPORTES?",
    r"FISIC[OA]",
    r"\bHC\b",
    r"HISTORIA CLINICA",
    r"SE EVIDENCIA",
    r"EL INGRESO FUE EL DIA",
]

MAGNETIC_KEYWORDS = [
    r"MAGNETIC[OA]",
    r"FURIPS",
    r"FORMULARIO",
]

OUT_OF_SCOPE_PATTERNS = [
    r"FECHA DE EVENTO",
    r"EVENTO CATASTROFICO",
    r"ACCIDENTE",
    r"POLIZA",
    r"TIPO DE EVENTO",
    r"CONDICION DEL ACCIDENTADO",
    r"DOCUMENTO FISICO",
]


def parse_annotation_2103(anotacion: str) -> Optional[dict]:
    """
    Retorna:
      None -> fuera de alcance
      dict -> decisión preliminar para ingreso/egreso
    """
    t = norm_text(anotacion)

    if not t:
        return None

    # Si la anotación es claramente de otros campos de 2103, se ignora.
    if any(re.search(p, t) for p in OUT_OF_SCOPE_PATTERNS):
        if not re.search(r"INGRESO|EGRESO|EGREO|FECHAS DE ATENCION", t):
            return None

    has_ing = "INGRESO" in t
    has_egr = ("EGRESO" in t) or ("EGREO" in t)
    if not (has_ing or has_egr):
        return None

    dates = [d[2] for d in extract_dates_with_pos(t)]
    uniq_dates: list[str] = []
    for d in dates:
        if d not in uniq_dates:
            uniq_dates.append(d)

    # Casos mixtos ingreso + egreso: conservador
    if has_ing and has_egr:
        # Caso especial: una sola fecha soporte y una magnética, pero el texto dice
        # "INGRESO Y EGRESO MAGNETICO ... VS ... ATENCION ...". Esto puede ser ambulatorio,
        # pero como no tenemos el FURIPS1 ni la HC completa, lo dejamos en revisión.
        return {
            "estado": "REQUIERE_REVISION",
            "campo_objetivo": "ambos",
            "fecha_actual_detectada": None,
            "fecha_nueva": None,
            "motivo": "La glosa menciona ingreso y egreso a la vez; con solo la anotación no es suficientemente seguro corregir ambos campos.",
            "confianza": "baja",
        }

    field = "fecha_ingreso" if has_ing else "fecha_egreso"

    # Patrones muy explícitos
    # 1) "SE EVIDENCIA ... dd/mm/yyyy"
    explicit_support = nearest_date_after(
        t,
        [
            r"SE EVIDENCIA(?: EN)?(?: FOLIO)?(?: \d+)?",
            r"SOPORTES?(?: \w+){0,6}",
            r"FISIC[OA](?: \w+){0,6}",
            r"\bHC\b(?: \w+){0,6}",
            r"HISTORIA CLINICA(?: \w+){0,6}",
            r"EL INGRESO FUE EL DIA",
        ],
    )
    explicit_magnetic = nearest_date_after(t, MAGNETIC_KEYWORDS)

    if explicit_support and explicit_magnetic and explicit_support != explicit_magnetic:
        return {
            "estado": "SUBSANADO_FIRME",
            "campo_objetivo": field,
            "fecha_actual_detectada": explicit_magnetic,
            "fecha_nueva": explicit_support,
            "motivo": "La anotación trae fecha soporte/física/HC explícita y fecha magnética explícita.",
            "confianza": "alta",
        }

    # Soporte explícito sin fecha magnética visible, pero sigue siendo útil para corregir
    if explicit_support and not explicit_magnetic:
        return {
            "estado": "SUBSANADO_FIRME",
            "campo_objetivo": field,
            "fecha_actual_detectada": None,
            "fecha_nueva": explicit_support,
            "motivo": "La anotación trae una fecha soporte/física/HC explícita para el campo objetivo.",
            "confianza": "media",
        }

    # Caso simple: FECHA INGRESO). SE EVIDENCIA EN FOLIO 7 22/04/2025
    m_simple = re.search(
        r"(FECHA(?:S)?(?: DE)? (?:INGRESO|EGRESO|EGREO)).*?(SE EVIDENCIA|FOLIO|SOPORTES?|FISIC[OA]|HC).*?((?:20\d{2}[\/\-\s]\d{1,2}[\/\-\s]\d{1,2})|(?:\d{1,2}[\/\-\s]\d{1,2}[\/\-\s]20\d{2})|(?:\d{1,2}\s+DE\s+[A-Z]+\s+20\d{2}))",
        t,
    )
    if m_simple:
        extracted = extract_dates_with_pos(m_simple.group(0))
        if extracted:
            return {
                "estado": "SUBSANADO_FIRME",
                "campo_objetivo": field,
                "fecha_actual_detectada": explicit_magnetic,
                "fecha_nueva": extracted[-1][2],
                "motivo": "La anotación trae una fecha soporte explícita asociada al campo objetivo.",
                "confianza": "media",
            }

    return {
        "estado": "REQUIERE_REVISION",
        "campo_objetivo": field,
        "fecha_actual_detectada": explicit_magnetic,
        "fecha_nueva": None,
        "motivo": "La glosa es de ingreso/egreso, pero no trae una fecha soporte explícita suficientemente clara para corregir automáticamente.",
        "confianza": "baja",
    }


def load_excel_hoja1(path: str) -> pd.DataFrame:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["Hoja1"]
    rows = ws.iter_rows(values_only=True)
    headers = next(rows)
    df = pd.DataFrame(list(rows), columns=headers)
    df["Descripción Glosa"] = df["Descripción Glosa"].astype(str)
    df["Descripción Anotación"] = df["Descripción Anotación"].astype(str)
    df["glosa_code"] = df["Descripción Glosa"].str.extract(r"^\s*(\d{4})")
    return df


def audit_excel_2103(path: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = load_excel_hoja1(path)
    sub = df[df["glosa_code"] == "2103"].copy()

    decisions: list[Decision2103] = []
    for idx, row in sub.iterrows():
        anot = str(row.get("Descripción Anotación", "") or "")
        parsed = parse_annotation_2103(anot)
        if parsed is None:
            decisions.append(
                Decision2103(
                    fila_excel=int(idx) + 2,  # +2 por cabecera Excel
                    factura=str(row.get("Número Factura", "") or ""),
                    estado="IGNORAR_FUERA_DE_ALCANCE",
                    campo_objetivo=None,
                    fecha_actual_detectada=None,
                    fecha_nueva=None,
                    motivo="La glosa 2103 no corresponde a fecha de ingreso/egreso de FURIPS1.",
                    confianza="alta",
                    anotacion=anot,
                )
            )
        else:
            decisions.append(
                Decision2103(
                    fila_excel=int(idx) + 2,
                    factura=str(row.get("Número Factura", "") or ""),
                    estado=parsed["estado"],
                    campo_objetivo=parsed["campo_objetivo"],
                    fecha_actual_detectada=parsed["fecha_actual_detectada"],
                    fecha_nueva=parsed["fecha_nueva"],
                    motivo=parsed["motivo"],
                    confianza=parsed["confianza"],
                    anotacion=anot,
                )
            )

    out = pd.DataFrame([asdict(d) for d in decisions])

    target = out[out["estado"] != "IGNORAR_FUERA_DE_ALCANCE"].copy()
    return out, target


def dedupe_corrections(target_df: pd.DataFrame) -> pd.DataFrame:
    """
    Muchas veces la misma factura aparece repetida por varias líneas glosadas.
    Deduplicamos por factura + campo + fecha_nueva.
    """
    cols = ["factura", "campo_objetivo", "fecha_nueva", "estado", "motivo", "confianza"]
    ded = target_df[cols].drop_duplicates().copy()
    return ded


def apply_corrections_to_furips1_csv(
    furips1_csv_in: str,
    corrections_df: pd.DataFrame,
    furips1_csv_out: str,
) -> pd.DataFrame:
    """
    Espera un CSV con columnas:
    - factura
    - fecha_ingreso
    - fecha_egreso
    """
    df = pd.read_csv(furips1_csv_in, dtype=str).fillna("")
    required = {"factura", "fecha_ingreso", "fecha_egreso"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"El CSV FURIPS1 no tiene las columnas requeridas: {sorted(missing)}")

    ded = corrections_df[
        corrections_df["estado"] == "SUBSANADO_FIRME"
    ].drop_duplicates(subset=["factura", "campo_objetivo", "fecha_nueva"])

    updates = 0
    for _, row in ded.iterrows():
        factura = str(row["factura"])
        campo = str(row["campo_objetivo"])
        fecha = str(row["fecha_nueva"] or "")
        if not fecha:
            continue
        if campo in {"fecha_ingreso", "fecha_egreso"}:
            mask = df["factura"].astype(str) == factura
            if mask.any():
                df.loc[mask, campo] = fecha
                updates += int(mask.sum())

    df.to_csv(furips1_csv_out, index=False, encoding="utf-8-sig")
    return df


def write_decisions_csv(df: pd.DataFrame, out_path: str) -> None:
    df.to_csv(out_path, index=False, encoding="utf-8-sig")


def main():
    p = argparse.ArgumentParser(description="Auditar glosas 2103 de ingreso/egreso para FURIPS1.")
    p.add_argument("--excel", required=True, help="Ruta al Excel de glosas")
    p.add_argument("--out-csv", required=True, help="CSV de decisiones fila a fila")
    p.add_argument("--out-dedup-csv", required=True, help="CSV deduplicado de correcciones por factura/campo")
    p.add_argument("--furips1-csv-in", default="", help="CSV FURIPS1 ya parseado (opcional)")
    p.add_argument("--furips1-csv-out", default="", help="CSV FURIPS1 corregido (opcional)")
    args = p.parse_args()

    full_df, target_df = audit_excel_2103(args.excel)
    ded = dedupe_corrections(target_df)

    write_decisions_csv(full_df, args.out_csv)
    write_decisions_csv(ded, args.out_dedup_csv)

    if args.furips1_csv_in and args.furips1_csv_out:
        apply_corrections_to_furips1_csv(args.furips1_csv_in, ded, args.furips1_csv_out)

    total_2103 = int((full_df["estado"] != "IGNORAR_FUERA_DE_ALCANCE").sum())
    auto_ok = int((full_df["estado"] == "SUBSANADO_FIRME").sum())
    review = int((full_df["estado"] == "REQUIERE_REVISION").sum())

    print(f"Glosas 2103 objetivo (ingreso/egreso): {total_2103}")
    print(f"Auto-corregibles seguras: {auto_ok}")
    print(f"Requieren revisión: {review}")
    print(f"CSV completo: {args.out_csv}")
    print(f"CSV deduplicado: {args.out_dedup_csv}")


if __name__ == "__main__":
    main()
