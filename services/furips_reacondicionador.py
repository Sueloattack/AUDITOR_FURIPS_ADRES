"""
Reacondicionador FURIPS previo a auditoria.

Reglas clave:
- Mantiene la logica de seleccion por glosa para decidir facturas elegibles.
- Soporta objetivo de conciliacion por factura: glosado, reclamado o auto.
- En FURIPS1 actualiza campos 96 y 97 con el objetivo seleccionado.
"""
from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from schemas import furips1_schema as f1
from schemas import furips2_schema as f2
from services.excel_reader import leer_excel_glosas, leer_excel_resumen_facturas
from services.parser import get_campo, guardar_furips, parsear_furips


UMBRAL_GLOSA_MIN = 5000
MODO_TARGET_VALIDOS = {"glosado", "reclamado", "auto"}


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


def _to_int(valor: str) -> int:
	try:
		return int(round(float(str(valor).strip() or "0")))
	except Exception:
		return 0


def _normalizar_texto(s: str) -> str:
	return re.sub(r"\s+", " ", (s or "").strip().lower())


def _tokens_desc(s: str) -> set:
	texto = _normalizar_texto(s)
	tokens = re.findall(r"[a-z0-9]+", texto)
	return {t for t in tokens if len(t) >= 4}


def _map_tipo_elemento_a_f2(tipo_elemento: str) -> str | None:
	tipo = _normalizar_texto(tipo_elemento)
	if "insumo" in tipo:
		return "5"
	return None


def _es_codigo_padre(fila: List[str]) -> bool:
	tipo = str(get_campo(fila, f2.IDX_TIPO) or "").strip()
	cant = _to_int(get_campo(fila, f2.IDX_CANTIDAD))
	vtotal = _to_int(get_campo(fila, f2.IDX_VLR_TOTAL))
	vreclam = _to_int(get_campo(fila, f2.IDX_VLR_RECLAM))
	return tipo == f2.CODIGO_PADRE_TIPO_SERVICIO and cant == 0 and vtotal == 0 and vreclam == 0


def _consecutivo_f2(fila: List[str]) -> int | None:
	texto = str(get_campo(fila, f2.IDX_CONSECUTIVO) or "").strip()
	if not texto:
		return None
	try:
		return int(round(float(texto)))
	except Exception:
		return None


def _score_match_sin_consecutivo(fila: List[str], det: Dict) -> int:
	cod_det = str(det.get("codigo_elemento") or "").strip()
	desc_det = _normalizar_texto(str(det.get("descripcion_elemento") or ""))
	tipo_det = str(det.get("tipo_elemento") or "")
	tipo_det_f2 = _map_tipo_elemento_a_f2(tipo_det)

	tipo_fila = str(get_campo(fila, f2.IDX_TIPO) or "").strip()
	if tipo_det_f2 and tipo_fila != tipo_det_f2:
		return 0

	cod_fila = str(get_campo(fila, f2.IDX_CODIGO) or "").strip()
	desc_fila = _normalizar_texto(str(get_campo(fila, f2.IDX_DESCRIPCION) or ""))

	if cod_det and cod_det == cod_fila and desc_det and desc_det == desc_fila:
		return 100
	if cod_det and cod_det == cod_fila:
		return 80
	if desc_det and desc_det == desc_fila:
		return 60

	tk_det = _tokens_desc(desc_det)
	if not tk_det:
		return 0
	tk_fila = _tokens_desc(desc_fila)
	overlap = len(tk_det & tk_fila)
	if overlap >= 2:
		return 20 + overlap
	return 0


def _normalizar_modo_target(modo_target: str | None) -> str:
	modo = str(modo_target or "glosado").strip().lower()
	if modo not in MODO_TARGET_VALIDOS:
		return "glosado"
	return modo


def _resolver_objetivo_factura(v_reclamado: int, v_aprobado: int, v_glosado: int, modo_target: str) -> tuple[str, int]:
	if modo_target == "glosado":
		return "glosado", max(0, v_glosado)
	if modo_target == "reclamado":
		return "reclamado", max(0, v_reclamado)

	# Modo auto: prioriza glosado en casos de glosa total, de lo contrario reclamado.
	if v_glosado > 0 and v_aprobado == 0:
		return "glosado", max(0, v_glosado)
	if v_reclamado > 0:
		return "reclamado", max(0, v_reclamado)
	return "glosado", max(0, v_glosado)


def reacondicionar_desde_excel(
	ruta_excel: str,
	ruta_furips1: str,
	ruta_furips2: str,
	salida_dir: str,
	job_id: str,
	modo_target: str = "glosado",
	logger_cb: Callable[[str, str], None] | None = None,
) -> Dict:
	def log(msg: str, nivel: str = "INFO"):
		if logger_cb:
			logger_cb(msg, nivel)

	# Hoja1: detalle de glosas (puede venir duplicada por motivos).
	glosas = leer_excel_glosas(ruta_excel, solo_quirurgicas_2108=False, sheet_name="Hoja1")
	# Hoja2: resumen confiable por factura (sin duplicados), fuente oficial de valores.
	try:
		resumen_hoja2 = leer_excel_resumen_facturas(ruta_excel, sheet_name="Hoja2")
	except Exception:
		resumen_hoja2 = leer_excel_resumen_facturas(ruta_excel, sheet_name=1)

	filas_f1 = parsear_furips(ruta_furips1, f1.NUM_COLUMNAS) or []
	filas_f2 = parsear_furips(ruta_furips2, f2.NUM_COLUMNAS) or []
	modo_target = _normalizar_modo_target(modo_target)

	log(f"[REACOND] Glosas cargadas Hoja1: {len(glosas)}")
	log(f"[REACOND] Facturas resumen Hoja2: {len(resumen_hoja2)}")
	log(f"[REACOND] Filas FURIPS1: {len(filas_f1)}")
	log(f"[REACOND] Filas FURIPS2: {len(filas_f2)}")
	log(f"[REACOND] Modo target: {modo_target}")

	por_factura = defaultdict(lambda: {
		"valor_reclamado": 0,
		"valor_aprobado": 0,
		"valor_glosado": 0,
		"num_glosas": 0,
		"detalles_glosa": [],
	})

	for g in glosas:
		fact = g.factura.strip()
		extra = g.datos_extra or {}
		valor_reclamado = int(extra.get("valor_reclamado") or 0)
		valor_aprobado = int(extra.get("valor_aprobado") or 0)
		valor_glosado = int(extra.get("valor_glosado") or 0)
		cod_elem = str(extra.get("codigo_elemento") or "").strip()
		tipo_elem = str(extra.get("tipo_elemento") or "")
		desc_elem = str(extra.get("descripcion_elemento") or "")
		consec_item = extra.get("consecutivo_item")

		por_factura[fact]["valor_reclamado"] = max(por_factura[fact]["valor_reclamado"], max(0, valor_reclamado))
		por_factura[fact]["valor_aprobado"] = max(por_factura[fact]["valor_aprobado"], max(0, valor_aprobado))
		por_factura[fact]["valor_glosado"] = max(por_factura[fact]["valor_glosado"], max(0, valor_glosado))
		por_factura[fact]["num_glosas"] += 1
		if valor_glosado > 0:
			por_factura[fact]["detalles_glosa"].append({
				"consecutivo_item": consec_item,
				"tipo_elemento": tipo_elem,
				"codigo_elemento": cod_elem,
				"descripcion_elemento": desc_elem,
				"valor_reclamado": max(0, valor_reclamado),
				"valor_aprobado": max(0, valor_aprobado),
				"valor_glosado": max(0, valor_glosado),
			})

	for factura, vals in resumen_hoja2.items():
		factura_norm = str(factura).strip()
		_ = por_factura[factura_norm]
		por_factura[factura_norm]["valor_reclamado"] = int(vals.get("valor_reclamado", 0) or 0)
		por_factura[factura_norm]["valor_aprobado"] = int(vals.get("valor_aprobado", 0) or 0)
		por_factura[factura_norm]["valor_glosado"] = int(vals.get("valor_glosado", 0) or 0)

	resumen_facturas: List[Dict] = []
	facturas_elegibles = set()
	facturas_descartadas = set()

	for factura, data in por_factura.items():
		v_reclamado = int(data["valor_reclamado"])
		v_aprobado = int(data["valor_aprobado"])
		v_glosado = int(data["valor_glosado"])
		tipo_objetivo, valor_objetivo = _resolver_objetivo_factura(v_reclamado, v_aprobado, v_glosado, modo_target)
		data["tipo_objetivo"] = tipo_objetivo
		data["valor_objetivo"] = valor_objetivo
		if v_reclamado > 0:
			pct = round((v_glosado / v_reclamado) * 100, 2)
			obs = ""
		else:
			pct = 0.0
			obs = "VALOR RECLAMADO EN 0"

		num_glosas_factura = int(data["num_glosas"])
		estado = "MANEJAR"
		obs_estado = obs
		if v_glosado == 0:
			estado = "PAGADA"
			obs_estado = (obs_estado + " | " if obs_estado else "") + "SIN GLOSA (PAGADA)"
			facturas_descartadas.add(factura)
		elif v_glosado < UMBRAL_GLOSA_MIN:
			estado = "EXCLUIDA_UMBRAL"
			obs_estado = (obs_estado + " | " if obs_estado else "") + f"GLOSA < {UMBRAL_GLOSA_MIN}"
			facturas_descartadas.add(factura)
		else:
			facturas_elegibles.add(factura)

		resumen_facturas.append(ResumenFacturaReacondicionada(
			factura=factura,
			valor_reclamado=v_reclamado,
			valor_aprobado=v_aprobado,
			valor_glosado=v_glosado,
			porcentaje_glosa=pct,
			estado=estado,
			glosas_factura=num_glosas_factura,
			observacion=obs_estado,
		).__dict__)

	filas_f2_por_factura = defaultdict(list)
	for fila in filas_f2:
		factura = str(get_campo(fila, f2.IDX_FACTURA) or "").strip()
		if factura in facturas_elegibles:
			filas_f2_por_factura[factura].append(fila)

	nuevo_f2: List[List[str]] = []
	conciliacion_f2: Dict[str, Tuple[int, int]] = {}

	for factura in sorted(facturas_elegibles):
		info = por_factura.get(factura, {})
		detalles = info.get("detalles_glosa", [])
		target_objetivo = int(info.get("valor_objetivo", 0))
		lineas = filas_f2_por_factura.get(factura, [])

		if not lineas:
			conciliacion_f2[factura] = (0, target_objetivo)
			continue

		consec_no_nulos = [d.get("consecutivo_item") for d in detalles if d.get("consecutivo_item") is not None]
		todos_menos_uno = bool(consec_no_nulos) and all(int(c) == -1 for c in consec_no_nulos)

		# Caso ADRES total/devolucion: si Hoja1 marca -1, no se toca FURIPS2 de la factura.
		if todos_menos_uno:
			for fila in lineas:
				nuevo_f2.append(list(fila))
			suma_exacta = sum(_to_int(get_campo(fila, f2.IDX_VLR_TOTAL)) for fila in lineas)
			conciliacion_f2[factura] = (suma_exacta, target_objetivo)
			continue

		detalles_por_consec = defaultdict(list)
		detalles_sin_consec = []
		for det in detalles:
			consec = det.get("consecutivo_item")
			if consec is None:
				detalles_sin_consec.append(det)
				continue
			try:
				consec_int = int(consec)
			except Exception:
				detalles_sin_consec.append(det)
				continue
			if consec_int == -1:
				continue
			detalles_por_consec[consec_int].append(det)

		usados_sin_consec = set()
		lineas_factura_out: List[List[str]] = []

		for fila in lineas:
			fila_out = list(fila)
			if _es_codigo_padre(fila_out):
				lineas_factura_out.append(fila_out)
				continue

			matches = []
			consec_fila = _consecutivo_f2(fila_out)
			if consec_fila is not None:
				matches = list(detalles_por_consec.get(consec_fila, []))

			if not matches and detalles_sin_consec:
				mejor_idx = None
				mejor_score = 0
				for idx_det, det in enumerate(detalles_sin_consec):
					if idx_det in usados_sin_consec:
						continue
					score = _score_match_sin_consecutivo(fila_out, det)
					if score > mejor_score:
						mejor_score = score
						mejor_idx = idx_det
				if mejor_idx is not None and mejor_score > 0:
					usados_sin_consec.add(mejor_idx)
					matches = [detalles_sin_consec[mejor_idx]]

			if not matches:
				lineas_factura_out.append(fila_out)
				continue

			valor_aprobado_match = max(int(m.get("valor_aprobado") or 0) for m in matches)
			valor_glosado_match = max(int(m.get("valor_glosado") or 0) for m in matches)

			# Solo se modifica en glosa parcial (aprobado > 0 y glosado > 0).
			if valor_aprobado_match > 0 and valor_glosado_match > 0:
				fila_out[f2.IDX_VLR_TOTAL] = str(valor_aprobado_match)
				fila_out[f2.IDX_VLR_RECLAM] = str(valor_aprobado_match)
				cant = _to_int(get_campo(fila_out, f2.IDX_CANTIDAD))
				if cant > 0:
					fila_out[f2.IDX_VLR_UNIT] = str(int(valor_aprobado_match / cant))
				else:
					fila_out[f2.IDX_VLR_UNIT] = str(valor_aprobado_match)
				lineas_factura_out.append(fila_out)
				continue

			# Glosa total (aprobado 0, glosado > 0): se elimina la linea, salvo cod padre.
			if valor_aprobado_match <= 0 and valor_glosado_match > 0:
				continue

			lineas_factura_out.append(fila_out)

		nuevo_f2.extend(lineas_factura_out)
		suma_factura = sum(_to_int(get_campo(fila, f2.IDX_VLR_TOTAL)) for fila in lineas_factura_out)
		conciliacion_f2[factura] = (suma_factura, target_objetivo)

	nuevo_f1: List[List[str]] = []
	for fila in filas_f1:
		factura = str(get_campo(fila, f1.IDX_FACTURA) or "").strip()
		if factura not in facturas_elegibles:
			continue
		valor_objetivo = int(por_factura[factura].get("valor_objetivo", 0))
		fila[f1.IDX_FACTURA] = factura
		fila[96] = str(max(0, valor_objetivo))
		fila[97] = str(max(0, valor_objetivo))
		nuevo_f1.append(fila)

	os.makedirs(salida_dir, exist_ok=True)
	ruta_f1_out = os.path.abspath(os.path.join(salida_dir, f"FURIPS1_reacondicionado_{job_id}.txt"))
	ruta_f2_out = os.path.abspath(os.path.join(salida_dir, f"FURIPS2_reacondicionado_{job_id}.txt"))
	guardar_furips(nuevo_f1, ruta_f1_out)
	guardar_furips(nuevo_f2, ruta_f2_out)

	log(f"[REACOND] FURIPS1 reacondicionado: {ruta_f1_out}")
	log(f"[REACOND] FURIPS2 reacondicionado: {ruta_f2_out}")
	log(f"[REACOND] Facturas elegibles: {len(facturas_elegibles)}")
	log(f"[REACOND] Facturas excluidas por umbral: {len(facturas_descartadas)}")

	glosas_totales = len(glosas)
	glosas_manejadas = sum(
		int(item.get("glosas_factura", 0))
		for item in resumen_facturas
		if item.get("estado") == "MANEJAR"
	)

	resumen_control = {
		"glosas_totales_excel": glosas_totales,
		"glosas_a_manejar": glosas_manejadas,
		"facturas_totales": len(resumen_facturas),
		"facturas_a_manejar": len(facturas_elegibles),
		"facturas_excluidas": len(facturas_descartadas),
		"modo_target": modo_target,
	}

	return {
		"furips1_reacondicionado": ruta_f1_out,
		"furips2_reacondicionado": ruta_f2_out,
		"resumen_facturas": resumen_facturas,
		"resumen_control": resumen_control,
		"conciliacion_f2": {
			factura: {
				"sum_f2_valor_resultante": vals[0],
				"target_excel_valor_objetivo": vals[1],
				"target_tipo": por_factura.get(factura, {}).get("tipo_objetivo", modo_target),
				# Campos legacy para no romper consumidores existentes
				"sum_f2_valor_glosado": vals[0],
				"target_excel_valor_glosado": vals[1],
				"ok": vals[0] == vals[1],
			}
			for factura, vals in conciliacion_f2.items()
		},
	}
