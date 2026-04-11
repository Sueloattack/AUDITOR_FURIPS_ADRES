"""
Reacondicionador FURIPS previo a auditoria.

La salida FURIPS2 se reconstruye a partir del Excel ADRES y del FURIPS2
original, usando estas reglas operativas:
- Glosa total: copia completa de la factura original.
- Glosa parcial: reconstruccion desde Hoja1 con matching por factura,
  codigo, descripcion y valor glosado.
- Parciales: si el valor glosado es menor al reclamado, se genera una linea
  parcial por el valor glosado.
- Reglas especiales: 2110 reclasifica tipo, 3101+3201 usa maximo conteo,
  4308 exacta coexistente con parcial evita duplicacion funcional.
- Ajuste final: los valores quedan enteros y la suma por factura cuadra con
  el valor glosado de Hoja2 al peso.

FURIPS1 mantiene su comportamiento operativo: se emite solo para facturas con
glosa y actualiza campos 96 y 97 con el objetivo configurado.
"""
from __future__ import annotations

import math
import os
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

import openpyxl
import pandas as pd

from schemas import furips1_schema as f1
from schemas import furips2_schema as f2
from services.parser import get_campo, guardar_furips, parsear_furips


UMBRAL_GLOSA_MIN = 0
MODO_TARGET_VALIDOS = {"glosado", "reclamado", "auto"}
F2_COLUMNAS = ["factura", "consec", "tipo", "codigo", "descripcion", "cantidad", "vu", "vtf", "vtr"]


@dataclass
class ResumenFacturaReacondicionada:
	factura: str
	valor_reclamado: int
	valor_aprobado: int
	valor_glosado: int
	porcentaje_glosa: float
	estado: str
	glosas_factura: int
	observacion: str = ""


def _to_int(valor: object) -> int:
	try:
		return int(round(float(str(valor).strip() or "0")))
	except Exception:
		return 0


def _to_float(valor: object) -> float:
	try:
		return float(str(valor).strip() or "0")
	except Exception:
		return 0.0


def _format_num(valor: object) -> str:
	num = _to_float(valor)
	if abs(num - round(num)) < 1e-9:
		return str(int(round(num)))
	return f"{num:.2f}".rstrip("0").rstrip(".")


def _normalizar_texto(valor: object) -> str:
	texto = "" if valor is None else str(valor).upper()
	texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
	texto = re.sub(r"[^A-Z0-9 ]+", " ", texto)
	texto = re.sub(r"\s+", " ", texto).strip()
	return texto


def _extraer_codigo_glosa(valor: object) -> str:
	if valor is None:
		return ""
	match = re.match(r"^\s*(\d{4})", str(valor))
	return match.group(1) if match else ""


def _construir_mapa_radicacion(df1: pd.DataFrame, df2: pd.DataFrame) -> Dict[str, str]:
	mapa: Dict[str, str] = {}
	if not df1.empty and "Número Factura" in df1.columns:
		col_radicacion_h1 = "Número Radicación" if "Número Radicación" in df1.columns else None
		if col_radicacion_h1:
			for _, row in df1.iterrows():
				factura = str(row.get("Número Factura") or "").strip()
				radicacion = str(row.get(col_radicacion_h1) or "").strip()
				if factura and radicacion and factura not in mapa:
					mapa[factura] = radicacion
	if not df2.empty and "Número de Factura" in df2.columns:
		col_radicacion_h2 = "Número de Radicación" if "Número de Radicación" in df2.columns else None
		if col_radicacion_h2:
			for _, row in df2.iterrows():
				factura = str(row.get("Número de Factura") or "").strip()
				radicacion = str(row.get(col_radicacion_h2) or "").strip()
				if factura and radicacion and factura not in mapa:
					mapa[factura] = radicacion
	return mapa


def _es_codigo_padre(fila: List[str]) -> bool:
	tipo = str(get_campo(fila, f2.IDX_TIPO) or "").strip()
	cantidad = _to_int(get_campo(fila, f2.IDX_CANTIDAD))
	vtotal = _to_int(get_campo(fila, f2.IDX_VLR_TOTAL))
	vreclam = _to_int(get_campo(fila, f2.IDX_VLR_RECLAM))
	return tipo == f2.CODIGO_PADRE_TIPO_SERVICIO and cantidad == 0 and vtotal == 0 and vreclam == 0


def _tipo_from_excel(tipo_elemento: object, desc_norm: str = "") -> str:
	tipo_norm = _normalizar_texto(tipo_elemento)
	desc = desc_norm or ""
	if "PROCED" in tipo_norm:
		return "2"
	if "MEDIC" in tipo_norm:
		return "1"
	if "TRASLADO" in tipo_norm:
		return "4"
	if "MATERIAL DE OSTEOSINTESIS" in tipo_norm:
		return "7"
	if "DISPOSITIVOS" in tipo_norm:
		return "6"
	if "INSUMO" in tipo_norm:
		return "5"
	if "GLUCOMETRIA" in desc:
		return "8"
	return "6"


def _resolver_objetivo_factura(v_reclamado: int, v_aprobado: int, v_glosado: int, modo_target: str) -> tuple[str, int]:
	if modo_target == "glosado":
		return "glosado", max(0, v_glosado)
	if modo_target == "reclamado":
		return "reclamado", max(0, v_reclamado)
	if v_glosado > 0 and v_aprobado == 0:
		return "glosado", max(0, v_glosado)
	if v_reclamado > 0:
		return "reclamado", max(0, v_reclamado)
	return "glosado", max(0, v_glosado)


def _normalizar_modo_target(modo_target: str | None) -> str:
	modo = str(modo_target or "glosado").strip().lower()
	if modo not in MODO_TARGET_VALIDOS:
		return "glosado"
	return modo


def _obtener_hoja_por_nombre_o_posicion(workbook: openpyxl.Workbook, nombre: str, posicion: int):
	if nombre in workbook.sheetnames:
		return workbook[nombre]
	return workbook[workbook.sheetnames[posicion]]


def _cargar_excel_reconstruccion(ruta_excel: str) -> tuple[pd.DataFrame, pd.DataFrame]:
	workbook = openpyxl.load_workbook(ruta_excel, data_only=True)
	ws1 = _obtener_hoja_por_nombre_o_posicion(workbook, "Hoja1", 0)
	ws2 = _obtener_hoja_por_nombre_o_posicion(workbook, "Hoja2", 1)

	headers_1 = [celda.value for celda in next(ws1.iter_rows(min_row=1, max_row=1))]
	headers_2 = [celda.value for celda in next(ws2.iter_rows(min_row=1, max_row=1))]

	df1 = pd.DataFrame(list(ws1.iter_rows(min_row=2, values_only=True)), columns=headers_1)
	df2 = pd.DataFrame(list(ws2.iter_rows(min_row=2, values_only=True)), columns=headers_2)

	for columna in ["Cantidad Reclamado", "Valor Reclamado", "Cantidad Aprobada", "Valor Aprobado", "Valor Glosado"]:
		if columna in df1.columns:
			df1[columna] = pd.to_numeric(df1[columna], errors="coerce").fillna(0)

	for columna in ["Valor Reclamado", "Valor Aprobado", "Valor Glosado"]:
		if columna in df2.columns:
			df2[columna] = pd.to_numeric(df2[columna], errors="coerce").fillna(0)

	return df1, df2


def _cargar_furips2_df(ruta_furips2: str) -> tuple[list[list[str]], pd.DataFrame]:
	filas = parsear_furips(ruta_furips2, f2.NUM_COLUMNAS) or []
	df = pd.DataFrame(filas, columns=F2_COLUMNAS)
	if df.empty:
		return filas, df

	for columna in ["cantidad", "vu", "vtf", "vtr"]:
		df[columna] = pd.to_numeric(df[columna], errors="coerce").fillna(0)

	df["codigo_norm"] = df["codigo"].fillna("").astype(str).str.strip().str.upper()
	df["desc_norm"] = df["descripcion"].map(_normalizar_texto)
	df["orig_idx"] = range(len(df))
	return filas, df


def _clasificar_factura(row: pd.Series) -> str:
	if abs(float(row["Valor Aprobado"])) < 0.5:
		return "GLOSA_TOTAL"
	if float(row["Valor Aprobado"]) + 0.5 < float(row["Valor Reclamado"]):
		return "GLOSA_PARCIAL"
	return "SIN_GLOSA"


def _elegir_candidatos(
	invoice_df: pd.DataFrame,
	used_idxs: set[int],
	code_norm: str,
	desc_norm: str,
	value: Optional[float] = None,
	min_value: Optional[float] = None,
) -> pd.DataFrame:
	sub = invoice_df[~invoice_df["orig_idx"].isin(used_idxs)].copy()
	sub = sub[sub["vtr"] > 0].copy()

	if value is not None:
		sub = sub[sub["vtr"].round(2) == round(float(value), 2)]
	if min_value is not None:
		sub = sub[sub["vtr"] >= float(min_value)]

	code_matched = False
	if code_norm:
		matched = sub[sub["codigo_norm"] == code_norm]
		if len(matched):
			sub = matched
			code_matched = True

	matched_desc = sub[sub["desc_norm"] == desc_norm]
	if len(matched_desc):
		sub = matched_desc
	elif desc_norm and not code_matched:
		contains = sub[sub["desc_norm"].str.contains(re.escape(desc_norm), na=False)]
		if len(contains):
			sub = contains
		else:
			contains_inverse = sub[sub["desc_norm"].apply(lambda texto: desc_norm in texto if isinstance(texto, str) else False)]
			if len(contains_inverse):
				sub = contains_inverse

	return sub.sort_values("orig_idx").copy()


def _reclasificar_2110(base_row: pd.Series, excel_row: pd.Series) -> pd.Series:
	resultado = base_row.copy()
	desc_norm = _normalizar_texto(excel_row.get("Descripción Elemento", ""))
	if any(token in desc_norm for token in ["TORNILLO", "PLACA", "CLAVO", "PIN KIRSCHNER", "OSTEOSINTESIS", "WIRE", "HTA NANO"]):
		resultado["tipo"] = "7"
	else:
		resultado["tipo"] = "6"
	return resultado


def _crear_linea_parcial(base_row: pd.Series, excel_row: pd.Series) -> pd.Series:
	resultado = base_row.copy()
	valor_glosado = float(excel_row["Valor Glosado"])
	valor_unitario = float(base_row["vu"])
	cantidad_original = int(round(float(base_row["cantidad"])))
	cantidad = 1
	nuevo_vu = valor_glosado

	if valor_unitario > 0 and abs(valor_glosado / valor_unitario - round(valor_glosado / valor_unitario)) < 1e-9:
		cantidad_calculada = int(round(valor_glosado / valor_unitario))
		if cantidad_calculada >= 1:
			cantidad = cantidad_calculada
			nuevo_vu = valor_unitario

	if cantidad_original > 0 and cantidad > cantidad_original and valor_unitario > 0:
		cantidad = 1
		nuevo_vu = valor_glosado

	resultado["cantidad"] = _format_num(cantidad)
	resultado["vu"] = _format_num(nuevo_vu)
	resultado["vtf"] = _format_num(valor_glosado)
	resultado["vtr"] = _format_num(valor_glosado)

	if str(excel_row.get("glosa_code", "")) == "2110":
		resultado = _reclasificar_2110(resultado, excel_row)

	return resultado


def _crear_linea_sintetica(invoice_df: pd.DataFrame, excel_row: pd.Series) -> pd.Series:
	primera = invoice_df.iloc[0]
	valor_glosado = float(excel_row["Valor Glosado"])
	return pd.Series(
		{
			"factura": primera["factura"],
			"consec": primera["consec"],
			"tipo": _tipo_from_excel(excel_row.get("Tipo Elemento", ""), excel_row.get("desc_norm", "")),
			"codigo": str(excel_row.get("Cod Elemento") or ""),
			"descripcion": str(excel_row.get("Descripción Elemento") or "")[:100],
			"cantidad": "1",
			"vu": _format_num(valor_glosado),
			"vtf": _format_num(valor_glosado),
			"vtr": _format_num(valor_glosado),
			"codigo_norm": str(excel_row.get("cod_norm") or ""),
			"desc_norm": str(excel_row.get("desc_norm") or ""),
			"orig_idx": -1,
		}
	)


def _append_linea(
	output_rows: list[list[str]],
	audit_rows: list[dict],
	line: pd.Series,
	invoice: str,
	rule: str,
	excel_row: Optional[pd.Series],
) -> None:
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
			"orig_idx": int(line["orig_idx"]) if str(line.get("orig_idx", "")).lstrip("-").isdigit() else None,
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


def _reconstruir_base(df1s: pd.DataFrame, df2s: pd.DataFrame, furips2_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
	invoices = sorted(set(furips2_df["factura"]) & set(df2s["Número de Factura"]))
	output_rows: list[list[str]] = []
	audit_rows: list[dict] = []

	for invoice in invoices:
		invoice_df = furips2_df[furips2_df["factura"] == invoice].copy().sort_values("orig_idx")
		clasificacion = df2s.loc[df2s["Número de Factura"] == invoice, "clas"].iloc[0]
		used: set[int] = set()

		if clasificacion == "GLOSA_TOTAL":
			for _, line in invoice_df.iterrows():
				_append_linea(
					output_rows,
					audit_rows,
					pd.Series(
						{
							"factura": line["factura"],
							"consec": line["consec"],
							"tipo": line["tipo"],
							"codigo": line["codigo"],
							"descripcion": line["descripcion"],
							"cantidad": _format_num(line["cantidad"]),
							"vu": _format_num(line["vu"]),
							"vtf": _format_num(line["vtf"]),
							"vtr": _format_num(line["vtr"]),
							"orig_idx": line["orig_idx"],
						}
					),
					invoice,
					"GLOSA_TOTAL_COPY",
					None,
				)
			continue

		rows = df1s[df1s["Número Factura"] == invoice].copy().sort_values("orig_row_id")
		if rows.empty:
			continue

		for (desc_norm, code_norm), group in rows.groupby(["desc_norm", "cod_norm"], sort=False):
			group = group.sort_values("orig_row_id").copy()

			partial = group[(group["Valor Glosado"] > 0) & (group["Valor Glosado"] + 0.5 < group["Valor Reclamado"])].copy()
			exact = group.drop(partial.index).copy()

			for _, excel_row in partial.iterrows():
				cand = _elegir_candidatos(invoice_df, used, code_norm, desc_norm, min_value=float(excel_row["Valor Glosado"]))
				if len(cand):
					base_line = cand.iloc[0]
					used.add(int(base_line["orig_idx"]))
					out = _crear_linea_parcial(base_line, excel_row)
					_append_linea(output_rows, audit_rows, out, invoice, f"PARTIAL_{excel_row['glosa_code'] or 'PARTIAL'}", excel_row)
				else:
					synth = _crear_linea_sintetica(invoice_df, excel_row)
					_append_linea(output_rows, audit_rows, synth, invoice, f"SYNTH_PARTIAL_{excel_row['glosa_code'] or 'PARTIAL'}", excel_row)

			for value, group_exact in exact.groupby("Valor Glosado", sort=False):
				group_exact = group_exact.sort_values("orig_row_id").copy()
				cand = _elegir_candidatos(invoice_df, used, code_norm, desc_norm, value=float(value))
				available = len(cand)
				count = len(group_exact)
				codes = Counter(group_exact["glosa_code"])

				select = min(count, available) if available > 0 else 0

				if set(codes.keys()) <= {"3101", "3201"} and len(codes) >= 2:
					select = max(codes.values())
					if available > 0:
						select = min(select, available)

				if "4308" in codes and any(code != "4308" for code in codes) and len(partial) > 0:
					non_4308_rows = group_exact[group_exact["glosa_code"] != "4308"].copy()
					select = min(len(non_4308_rows), available)
					group_exact = non_4308_rows

				if select <= 0:
					continue

				chosen_excel = group_exact.head(select).copy()
				chosen_cand = cand.head(select).copy()

				for (_, excel_row), (_, base_line) in zip(chosen_excel.iterrows(), chosen_cand.iterrows()):
					used.add(int(base_line["orig_idx"]))
					out = pd.Series(
						{
							"factura": base_line["factura"],
							"consec": base_line["consec"],
							"tipo": base_line["tipo"],
							"codigo": base_line["codigo"],
							"descripcion": base_line["descripcion"],
							"cantidad": _format_num(base_line["cantidad"]),
							"vu": _format_num(base_line["vu"]),
							"vtf": _format_num(base_line["vtf"]),
							"vtr": _format_num(base_line["vtr"]),
							"orig_idx": base_line["orig_idx"],
						}
					)
					if str(excel_row["glosa_code"]) == "2110":
						out = _reclasificar_2110(out, excel_row)
						rule = "RECLASIF_2110"
					else:
						rule = f"EXACT_{excel_row['glosa_code'] or 'EXACT'}"
					_append_linea(output_rows, audit_rows, out, invoice, rule, excel_row)

	out_df = pd.DataFrame(output_rows, columns=F2_COLUMNAS)
	audit_df = pd.DataFrame(audit_rows)
	return out_df, audit_df


def _integerizar_lineas_problema(out_df: pd.DataFrame, df2s: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
	if out_df.empty:
		return out_df.copy(), pd.DataFrame(columns=["factura", "line_index", "descripcion", "codigo", "old_value", "new_value", "rounded_up"])

	ajustado = out_df.copy()
	for columna in ["cantidad", "vu", "vtf", "vtr"]:
		ajustado[columna] = pd.to_numeric(ajustado[columna], errors="coerce")

	es_decimal = (
		ajustado[["vu", "vtf", "vtr"]]
		.apply(lambda col: col.map(lambda valor: abs(float(valor) - round(float(valor))) > 1e-9))
		.any(axis=1)
	)

	problem_invoices = sorted(ajustado.loc[es_decimal, "factura"].dropna().unique().tolist())
	adjustment_records: list[dict] = []

	for invoice in problem_invoices:
		sub_indexes = ajustado.index[ajustado["factura"] == invoice].tolist()
		decimal_indexes = [idx for idx in sub_indexes if bool(es_decimal.loc[idx])]
		if not decimal_indexes:
			continue

		target_exact = float(df2s.loc[df2s["Número de Factura"] == invoice, "Valor Glosado"].iloc[0])
		target_round = int(math.floor(target_exact + 0.5))
		integer_sum = float(ajustado.loc[[idx for idx in sub_indexes if idx not in decimal_indexes], "vtr"].sum())

		floor_values = [math.floor(float(ajustado.loc[idx, "vtr"])) for idx in decimal_indexes]
		fraction_values = [float(ajustado.loc[idx, "vtr"]) - math.floor(float(ajustado.loc[idx, "vtr"])) for idx in decimal_indexes]
		need = int(round(target_round - integer_sum - sum(floor_values)))

		order = sorted(range(len(decimal_indexes)), key=lambda pos: (-fraction_values[pos], decimal_indexes[pos]))
		ups = set(order[: max(0, need)])

		for pos, idx in enumerate(decimal_indexes):
			old_value = float(ajustado.loc[idx, "vtr"])
			new_value = floor_values[pos] + (1 if pos in ups else 0)

			for columna in ["vu", "vtf", "vtr"]:
				ajustado.loc[idx, columna] = new_value

			adjustment_records.append(
				{
					"factura": invoice,
					"line_index": idx,
					"descripcion": ajustado.loc[idx, "descripcion"],
					"codigo": ajustado.loc[idx, "codigo"],
					"old_value": old_value,
					"new_value": int(new_value),
					"rounded_up": "SI" if pos in ups else "NO",
				}
			)

	for columna in ["cantidad", "vu", "vtf", "vtr"]:
		ajustado[columna] = ajustado[columna].map(lambda valor: str(int(round(float(valor)))))

	return ajustado, pd.DataFrame(adjustment_records)


def _crear_validacion(df_out: pd.DataFrame, df2s: pd.DataFrame) -> pd.DataFrame:
	if df_out.empty:
		validacion = df2s[["Número de Factura", "Valor Glosado", "clas"]].copy()
		validacion["factura"] = validacion["Número de Factura"]
		validacion["out_sum"] = 0
		validacion["target_round"] = validacion["Valor Glosado"].apply(lambda valor: int(math.floor(float(valor) + 0.5)))
		validacion["ok_round"] = validacion["out_sum"] == validacion["target_round"]
		validacion["delta_vs_exact"] = validacion["out_sum"] - validacion["Valor Glosado"]
		return validacion

	tmp = df_out.copy()
	tmp["vtr_num"] = pd.to_numeric(tmp["vtr"], errors="coerce").fillna(0)
	sum_out = tmp.groupby("factura")["vtr_num"].sum().rename("out_sum").reset_index()

	validacion = df2s[["Número de Factura", "Valor Glosado", "clas"]].merge(sum_out, left_on="Número de Factura", right_on="factura", how="left")
	validacion["out_sum"] = validacion["out_sum"].fillna(0)
	validacion["target_round"] = validacion["Valor Glosado"].apply(lambda valor: int(math.floor(float(valor) + 0.5)))
	validacion["ok_round"] = validacion["out_sum"] == validacion["target_round"]
	validacion["delta_vs_exact"] = validacion["out_sum"] - validacion["Valor Glosado"]
	return validacion


def _dataframe_a_filas_furips(df: pd.DataFrame) -> list[list[str]]:
	if df.empty:
		return []
	filas: list[list[str]] = []
	for _, row in df.iterrows():
		filas.append([str(row[columna]) for columna in F2_COLUMNAS])
	return filas


def _construir_df1_reconstruccion(df1: pd.DataFrame, invoices_validas: set[str]) -> pd.DataFrame:
	if df1.empty:
		return df1.copy()

	df1s = df1[(df1["Número Factura"].isin(invoices_validas)) & (pd.to_numeric(df1["Valor Glosado"], errors="coerce").fillna(0) > 0)].copy()
	df1s["glosa_code"] = df1s["Descripción Glosa"].map(_extraer_codigo_glosa)
	df1s["cod_norm"] = df1s["Cod Elemento"].fillna("").astype(str).str.strip().str.upper()
	df1s["desc_norm"] = df1s["Descripción Elemento"].map(_normalizar_texto)
	df1s["orig_row_id"] = range(len(df1s))
	return df1s


def _escribir_csv_seguro(df: pd.DataFrame, ruta: str) -> str:
	df.to_csv(ruta, index=False, encoding="utf-8-sig")
	return ruta


def _formatear_duracion(segundos: float) -> str:
	total = max(0, int(round(segundos)))
	horas, resto = divmod(total, 3600)
	minutos, segundos_final = divmod(resto, 60)
	partes = []
	if horas:
		partes.append(f"{horas}h")
	if minutos:
		partes.append(f"{minutos}min")
	if segundos_final or not partes:
		partes.append(f"{segundos_final}seg")
	return " ".join(partes)


def reacondicionar_desde_excel(
	ruta_excel: str,
	ruta_furips1: str,
	ruta_furips2: str,
	salida_dir: str,
	job_id: str,
	modo_target: str = "glosado",
	logger_cb: Callable[[str, str], None] | None = None,
) -> Dict:
	inicio = time.perf_counter()

	def log(msg: str, nivel: str = "INFO"):
		if logger_cb:
			logger_cb(msg, nivel)

	modo_target = _normalizar_modo_target(modo_target)
	df1, df2 = _cargar_excel_reconstruccion(ruta_excel)
	filas_f1 = parsear_furips(ruta_furips1, f1.NUM_COLUMNAS) or []
	_, furips2_df = _cargar_furips2_df(ruta_furips2)
	radicacion_por_factura = _construir_mapa_radicacion(df1, df2)

	log(f"[REACOND] Registros Hoja1: {len(df1)}")
	log(f"[REACOND] Facturas Hoja2: {len(df2)}")
	log(f"[REACOND] Filas FURIPS1: {len(filas_f1)}")
	log(f"[REACOND] Filas FURIPS2: {len(furips2_df)}")
	log(f"[REACOND] Modo target F1: {modo_target}")

	if furips2_df.empty:
		raise ValueError("No se pudo cargar FURIPS2 o el archivo esta vacio.")

	invoices_in_f2 = set(furips2_df["factura"].astype(str).str.strip())
	df2s = df2[df2["Número de Factura"].astype(str).isin(invoices_in_f2)].copy()
	df2s["Número de Factura"] = df2s["Número de Factura"].astype(str).str.strip()
	df2s["clas"] = df2s.apply(_clasificar_factura, axis=1)

	resumen_facturas: List[Dict] = []
	por_factura: Dict[str, Dict] = {}
	facturas_elegibles: set[str] = set()
	facturas_descartadas: set[str] = set()

	for _, row in df2s.sort_values("Número de Factura").iterrows():
		factura = str(row["Número de Factura"] or "").strip()
		if not factura:
			continue

		valor_reclamado = _to_int(row.get("Valor Reclamado", 0))
		valor_aprobado = _to_int(row.get("Valor Aprobado", 0))
		valor_glosado = _to_int(row.get("Valor Glosado", 0))
		tipo_objetivo_f1, valor_objetivo_f1 = _resolver_objetivo_factura(valor_reclamado, valor_aprobado, valor_glosado, modo_target)

		if valor_reclamado > 0:
			porcentaje = round((valor_glosado / valor_reclamado) * 100, 2)
			observacion_base = ""
		else:
			porcentaje = 0.0
			observacion_base = "VALOR RECLAMADO EN 0"

		glosas_factura = int((df1["Número Factura"].astype(str).str.strip() == factura).sum()) if "Número Factura" in df1.columns else 0

		estado = "MANEJAR"
		observacion = observacion_base
		if valor_glosado <= 0:
			estado = "PAGADA"
			observacion = (observacion + " | " if observacion else "") + "SIN GLOSA (PAGADA)"
			facturas_descartadas.add(factura)
		elif UMBRAL_GLOSA_MIN > 0 and valor_glosado < UMBRAL_GLOSA_MIN:
			estado = "EXCLUIDA_UMBRAL"
			observacion = (observacion + " | " if observacion else "") + f"GLOSA < {UMBRAL_GLOSA_MIN}"
			facturas_descartadas.add(factura)
		else:
			facturas_elegibles.add(factura)

		por_factura[factura] = {
			"valor_reclamado": valor_reclamado,
			"valor_aprobado": valor_aprobado,
			"valor_glosado": valor_glosado,
			"numero_radicacion": radicacion_por_factura.get(factura, ""),
			"tiene_pago_parcial": 1 if valor_reclamado > valor_glosado else 0,
			"clas": str(row.get("clas", "")),
			"tipo_objetivo": tipo_objetivo_f1,
			"valor_objetivo": valor_objetivo_f1,
			"estado": estado,
		}

		resumen_facturas.append(
			ResumenFacturaReacondicionada(
				factura=factura,
				valor_reclamado=valor_reclamado,
				valor_aprobado=valor_aprobado,
				valor_glosado=valor_glosado,
				porcentaje_glosa=porcentaje,
				estado=estado,
				glosas_factura=glosas_factura,
				observacion=observacion,
			).__dict__
		)

	df2_recon = df2s[df2s["Número de Factura"].isin(facturas_elegibles)].copy()
	df1_recon = _construir_df1_reconstruccion(df1, facturas_elegibles)

	log(f"[REACOND] Facturas con glosa a reconstruir: {len(facturas_elegibles)}")
	log(f"[REACOND] Filas Hoja1 glosadas utiles: {len(df1_recon)}")

	out_df_base, audit_df = _reconstruir_base(df1_recon, df2_recon, furips2_df)
	out_df_final, ajustes_df = _integerizar_lineas_problema(out_df_base, df2_recon)
	validacion_df = _crear_validacion(out_df_final, df2_recon)

	nuevo_f2 = _dataframe_a_filas_furips(out_df_final)
	conciliacion_f2: Dict[str, Tuple[int, int]] = {}
	for _, row in validacion_df.iterrows():
		factura = str(row.get("Número de Factura") or row.get("factura") or "").strip()
		conciliacion_f2[factura] = (_to_int(row.get("out_sum", 0)), _to_int(row.get("target_round", 0)))

	nuevo_f1: List[List[str]] = []
	for fila in filas_f1:
		factura = str(get_campo(fila, f1.IDX_FACTURA) or "").strip()
		if factura not in facturas_elegibles:
			continue
		valor_objetivo = int(por_factura[factura].get("valor_objetivo", 0))
		fila_out = list(fila)
		fila_out[f1.IDX_FACTURA] = factura
		fila_out[0] = str(por_factura[factura].get("numero_radicacion", "") or "")
		fila_out[1] = str(int(por_factura[factura].get("tiene_pago_parcial", 0)))
		fila_out[96] = str(max(0, valor_objetivo))
		fila_out[97] = str(max(0, valor_objetivo))
		nuevo_f1.append(fila_out)

	os.makedirs(salida_dir, exist_ok=True)
	ruta_f1_out = os.path.abspath(os.path.join(salida_dir, f"FURIPS1_reacondicionado_{job_id}.txt"))
	ruta_f2_out = os.path.abspath(os.path.join(salida_dir, f"FURIPS2_reacondicionado_{job_id}.txt"))

	guardar_furips(nuevo_f1, ruta_f1_out)
	guardar_furips(nuevo_f2, ruta_f2_out)

	ok_count = int(validacion_df["ok_round"].sum()) if not validacion_df.empty else 0
	total_count = len(validacion_df)
	duracion_segundos = time.perf_counter() - inicio
	duracion_humana = _formatear_duracion(duracion_segundos)

	log(f"[REACOND] FURIPS1 reacondicionado: {ruta_f1_out}")
	log(f"[REACOND] FURIPS2 reacondicionado: {ruta_f2_out}")
	log(f"[REACOND] Validacion facturas OK: {ok_count}/{total_count}")
	log(f"[REACOND] Este proceso se demoro {duracion_humana}")

	glosas_totales = int((pd.to_numeric(df1.get("Valor Glosado", pd.Series(dtype=float)), errors="coerce").fillna(0) > 0).sum()) if not df1.empty else 0
	glosas_manejadas = int(len(df1_recon))

	resumen_control = {
		"glosas_totales_excel": glosas_totales,
		"glosas_a_manejar": glosas_manejadas,
		"facturas_totales": len(resumen_facturas),
		"facturas_a_manejar": len(facturas_elegibles),
		"facturas_excluidas": len(facturas_descartadas),
		"modo_target": modo_target,
		"validacion_ok": ok_count,
		"validacion_total": total_count,
		"duracion_segundos": round(duracion_segundos, 2),
		"duracion_humana": duracion_humana,
	}

	return {
		"furips1_reacondicionado": ruta_f1_out,
		"furips2_reacondicionado": ruta_f2_out,
		"resumen_facturas": resumen_facturas,
		"resumen_control": resumen_control,
		"duracion_segundos": round(duracion_segundos, 2),
		"duracion_humana": duracion_humana,
		"conciliacion_f2": {
			factura: {
				"sum_f2_valor_resultante": valores[0],
				"target_excel_valor_objetivo": valores[1],
				"target_tipo": "glosado",
				"target_tipo_f1": por_factura.get(factura, {}).get("tipo_objetivo", modo_target),
				"target_excel_valor_glosado": valores[1],
				"target_excel_valor_f1_objetivo": por_factura.get(factura, {}).get("valor_objetivo", 0),
				"sum_f2_valor_glosado": valores[0],
				"ok": valores[0] == valores[1],
			}
			for factura, valores in conciliacion_f2.items()
		},
	}
