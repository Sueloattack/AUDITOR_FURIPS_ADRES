"""
Servidor Flask — AUDITOR FURIPS ADRES V4.0.
Expone la interfaz web y la API REST para gestionar el proceso de auditoría.
"""
import os
import uuid
import json
import time
import threading
import csv
import io
import zipfile
import re
import pandas as pd
from datetime import datetime
from flask import (
    Flask, request, jsonify, render_template,
    send_file, Response, stream_with_context
)
from flask_cors import CORS
from werkzeug.utils import secure_filename

import config
from pipeline import AuditorPipeline
from database.db_connector import probar_conexion
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.furips_reacondicionador import _cargar_excel_reconstruccion
from services.post_reforzar_2108_v2 import reforzar_post_2108_v2
from services.parser import parsear_furips, guardar_furips
from services.excel_reader import leer_excel_resumen_facturas
from reports.excel_reporter import generar_reporte_reacondicionamiento
from schemas import furips1_schema as f1_schema
from schemas import furips2_schema as f2_schema

# ─── App Setup ────────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "furips-secret-2025")
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
CORS(app)

# ─── Estado de Jobs (en memoria) ─────────────────────────────────────
# {job_id: {status, logs, result, error, created_at}}
jobs: dict = {}
jobs_lock = threading.Lock()

EXTENSIONES_PERMITIDAS = {".txt", ".xlsx", ".xls"}


def _ext_valida(filename: str) -> bool:
    return os.path.splitext(filename)[1].lower() in EXTENSIONES_PERMITIDAS


def _guardar_upload(archivo, nombre_destino: str) -> str:
    """Guarda un archivo subido y retorna la ruta."""
    ruta = os.path.join(config.UPLOAD_DIR, nombre_destino)
    archivo.save(ruta)
    return ruta


def _agregar_log(job_id: str, mensaje: str, nivel: str = "INFO"):
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id]["logs"].append({
                "ts":      datetime.now().strftime("%H:%M:%S"),
                "nivel":   nivel,
                "mensaje": mensaje,
            })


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


def _to_int(value) -> int:
    """Convierte valores numéricos heterogéneos a int seguro."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(round(value))
    txt = str(value).strip()
    if not txt:
        return 0
    txt = txt.replace("$", "").replace(" ", "")
    txt = txt.replace(".", "").replace(",", "")
    solo = "".join(ch for ch in txt if ch.isdigit() or ch == "-")
    if not solo or solo == "-":
        return 0
    try:
        return int(solo)
    except Exception:
        return 0


def _sheet_headers(schema: dict, columnas: int) -> list[str]:
    headers: list[str] = []
    for i in range(columnas):
        nombre = schema.get(i, {}).get("nombre", f"campo_{i+1}")
        headers.append(f"{i+1}. {nombre}")
    return headers


def _norm_str(value) -> str:
    return str(value or "").strip()


def _factura_key(value) -> str:
    """Normaliza factura para cruces tolerantes a formato."""
    raw = _norm_str(value).upper()
    if not raw:
        return ""
    return re.sub(r"[^A-Z0-9]", "", raw)


def _col_match(columns: list[str], patterns: list[str]) -> str | None:
    for pat in patterns:
        for col in columns:
            if re.search(pat, str(col), re.IGNORECASE):
                return str(col)
    return None


def _es_factura_header(texto: str) -> bool:
    txt = _norm_str(texto).lower()
    if not txt:
        return False
    return bool(re.search(r"n[úu]mero.*factura|factura", txt))


def _es_radic_header(texto: str) -> bool:
    txt = _norm_str(texto).lower()
    if not txt:
        return False
    return bool(re.search(r"n[úu]mero.*radic|numero.*radic|radicaci[oó]n|radicado|no\.?\s*radic", txt))


def _leer_radicaciones_por_factura(ruta_excel: str) -> dict[str, str]:
    """
    Lee cualquier hoja del Excel y arma mapa factura -> numero_radicacion.
    Busca columnas por nombre aproximado para tolerar variantes de encabezado.
    """
    if not ruta_excel or not os.path.isfile(ruta_excel):
        return {}

    out: dict[str, str] = {}

    # Paso 1: deteccion robusta de fila de encabezados por hoja (aunque no este en fila 1)
    try:
        hojas_raw = pd.read_excel(ruta_excel, sheet_name=None, header=None, dtype=str)
    except Exception:
        hojas_raw = {}

    for _, df in hojas_raw.items():
        try:
            work = df.fillna("")
            max_scan = min(len(work), 25)
            idx_header = None
            idx_fact = None
            idx_radic = None

            for i in range(max_scan):
                fila = [str(x) for x in work.iloc[i].tolist()]
                fact_idx_local = None
                rad_idx_local = None
                for j, cell in enumerate(fila):
                    if fact_idx_local is None and _es_factura_header(cell):
                        fact_idx_local = j
                    if rad_idx_local is None and _es_radic_header(cell):
                        rad_idx_local = j
                if fact_idx_local is not None and rad_idx_local is not None:
                    idx_header = i
                    idx_fact = fact_idx_local
                    idx_radic = rad_idx_local
                    break

            if idx_header is None or idx_fact is None or idx_radic is None:
                continue

            for i in range(idx_header + 1, len(work)):
                factura = _norm_str(work.iat[i, idx_fact] if idx_fact < work.shape[1] else "")
                radic = _norm_str(work.iat[i, idx_radic] if idx_radic < work.shape[1] else "")
                if not factura or not radic:
                    continue
                factura_k = _factura_key(factura)
                if factura_k and factura_k not in out:
                    out[factura_k] = radic
        except Exception:
            continue

    # Paso 2: fallback con lectura normal por nombres de columna
    if out:
        return out

    try:
        hojas = pd.read_excel(ruta_excel, sheet_name=None, dtype=str)
    except Exception:
        return {}

    patrones_factura = [r"n[úu]mero.*factura", r"factura"]
    patrones_radic = [r"n[úu]mero.*radic", r"numero.*radic", r"radicaci[oó]n", r"radicado", r"no\.?\s*radic"]

    for _, df in hojas.items():
        try:
            work = df.fillna("")
            cols = [str(c) for c in work.columns]
            col_fact = _col_match(cols, patrones_factura)
            col_rad = _col_match(cols, patrones_radic)
            if not col_fact or not col_rad:
                continue
            for _, row in work.iterrows():
                factura = _norm_str(row.get(col_fact, ""))
                radic = _norm_str(row.get(col_rad, ""))
                if not factura or not radic:
                    continue
                factura_k = _factura_key(factura)
                if factura_k and factura_k not in out:
                    out[factura_k] = radic
        except Exception:
            continue

    return out


def _aplicar_cruce_radicacion_furips1(ruta_f1: str, mapa_radic: dict[str, str]) -> int:
    """Escribe numero de radicacion en columna 1 de FURIPS1 (indice 0) por factura."""
    if not ruta_f1 or not os.path.isfile(ruta_f1):
        return 0

    rows = parsear_furips(ruta_f1, config.FURIPS1_COLUMNAS) or []
    cambios = 0
    dirty = False
    for row in rows:
        if len(row) > 1 and _norm_str(row[1]) != "0":
            row[1] = "0"
            dirty = True
        if len(row) <= config.F1_IDX_FACTURA:
            continue
        factura = _norm_str(row[config.F1_IDX_FACTURA])
        if not factura:
            continue
        radic = mapa_radic.get(_factura_key(factura))
        if not radic:
            continue
        if _norm_str(row[0]) != radic:
            row[0] = radic
            cambios += 1
            dirty = True

    if dirty:
        guardar_furips(rows, ruta_f1)
    return cambios


def _leer_resumen_pagos_editor(ruta_excel: str) -> dict[str, dict[str, int]]:
    """
    Lee resumen por factura usando la misma estrategia del reacondicionamiento
    (Hoja2 o segunda hoja por posicion), con fallback al lector general.
    """
    if not ruta_excel or not os.path.isfile(ruta_excel):
        return {}

    try:
        _, df2 = _cargar_excel_reconstruccion(ruta_excel)
        resumen: dict[str, dict[str, int]] = {}
        for _, row in df2.iterrows():
            factura = _norm_str(row.get("Número de Factura", ""))
            if not factura:
                continue
            resumen[factura] = {
                "valor_reclamado": _to_int(row.get("Valor Reclamado", 0)),
                "valor_aprobado": _to_int(row.get("Valor Aprobado", 0)),
                "valor_glosado": _to_int(row.get("Valor Glosado", 0)),
            }
        if resumen:
            return resumen
    except Exception:
        pass

    try:
        return leer_excel_resumen_facturas(ruta_excel) or {}
    except Exception:
        return {}


def _sync_editor_cruce(job: dict, editor: dict) -> bool:
    """Sincroniza cruce Excel->FURIPS en editor (radicacion + campo 2=0)."""
    rutas = job.get("rutas") or {}
    ruta_excel = rutas.get("excel")
    mapa_radic = _leer_radicaciones_por_factura(ruta_excel)
    changed = False

    f1_sheet = editor.get("furips1") or {}
    f1_rows = f1_sheet.get("rows") or []
    for row in f1_rows:
        if len(row) > 1 and _norm_str(row[1]) != "0":
            row[1] = "0"
            changed = True
        if len(row) <= config.F1_IDX_FACTURA:
            continue
        factura = _norm_str(row[config.F1_IDX_FACTURA])
        radic = mapa_radic.get(_factura_key(factura)) if factura else ""
        if radic and _norm_str(row[0]) != radic:
            row[0] = radic
            changed = True

    if mapa_radic:
        f2_sheet = editor.get("furips2") or {}
        f2_rows = f2_sheet.get("rows") or []
        aux_rows = f2_sheet.get("aux_rows") or [[] for _ in range(len(f2_rows))]
        aux_headers = f2_sheet.get("aux_headers") or []
        if "numero_radicacion_excel" not in aux_headers:
            aux_headers = ["numero_radicacion_excel"] + aux_headers
            aux_rows = [[""] + (r if isinstance(r, list) else []) for r in aux_rows]
            f2_sheet["aux_headers"] = aux_headers
            f2_sheet["aux_rows"] = aux_rows
            changed = True

        rad_idx = (f2_sheet.get("aux_headers") or []).index("numero_radicacion_excel")
        for i, row in enumerate(f2_rows):
            factura = _norm_str(row[config.F2_IDX_FACTURA]) if len(row) > config.F2_IDX_FACTURA else ""
            radic = mapa_radic.get(_factura_key(factura), "") if factura else ""
            if i >= len(f2_sheet["aux_rows"]):
                f2_sheet["aux_rows"].append([""] * len(f2_sheet["aux_headers"]))
            if rad_idx >= len(f2_sheet["aux_rows"][i]):
                f2_sheet["aux_rows"][i].extend([""] * (rad_idx - len(f2_sheet["aux_rows"][i]) + 1))
            if _norm_str(f2_sheet["aux_rows"][i][rad_idx]) != radic:
                f2_sheet["aux_rows"][i][rad_idx] = radic
                changed = True

    if changed:
        editor["dirty"] = True
        editor["updated_at"] = datetime.now().isoformat()
    return changed


def _build_editor(job: dict) -> dict:
    """Construye o devuelve el workbook editable en memoria para un job."""
    editor = job.get("editor_data")
    if editor:
        changed = _sync_editor_cruce(job, editor)
        if changed:
            _recalculate_resumen(editor)
        return editor

    rutas = job.get("rutas") or {}
    ruta_f1 = rutas.get("furips1")
    ruta_f2 = rutas.get("furips2")
    ruta_excel = rutas.get("excel")

    f1_rows = parsear_furips(ruta_f1, config.FURIPS1_COLUMNAS) if ruta_f1 else []
    f2_rows = parsear_furips(ruta_f2, config.FURIPS2_COLUMNAS) if ruta_f2 else []
    f1_rows = f1_rows or []
    f2_rows = f2_rows or []

    pagos = _leer_resumen_pagos_editor(ruta_excel)

    mapa_radic = _leer_radicaciones_por_factura(ruta_excel)

    if mapa_radic:
        for row in f1_rows:
            factura = _norm_str(row[config.F1_IDX_FACTURA]) if len(row) > config.F1_IDX_FACTURA else ""
            if not factura:
                continue
            radic = mapa_radic.get(_factura_key(factura))
            if radic:
                row[0] = radic

    for row in f1_rows:
        if len(row) > 1:
            row[1] = "0"

    f2_aux_headers = []
    f2_aux_rows = [[] for _ in range(len(f2_rows))]
    if mapa_radic:
        f2_aux_headers = ["numero_radicacion_excel"]
        for i, row in enumerate(f2_rows):
            factura = _norm_str(row[config.F2_IDX_FACTURA]) if len(row) > config.F2_IDX_FACTURA else ""
            f2_aux_rows[i] = [mapa_radic.get(_factura_key(factura), "")]

    editor = {
        "furips1": {
            "headers": _sheet_headers(f1_schema.ESQUEMA, config.FURIPS1_COLUMNAS),
            "rows": f1_rows,
            "aux_headers": [],
            "aux_rows": [[] for _ in range(len(f1_rows))],
        },
        "furips2": {
            "headers": _sheet_headers(f2_schema.ESQUEMA, config.FURIPS2_COLUMNAS),
            "rows": f2_rows,
            "aux_headers": f2_aux_headers,
            "aux_rows": f2_aux_rows,
        },
        "pagos": pagos,
        "resumen_rows": [],
        "dirty": False,
        "updated_at": datetime.now().isoformat(),
    }

    _recalculate_resumen(editor)
    _sync_editor_cruce(job, editor)
    _recalculate_resumen(editor)
    job["editor_data"] = editor
    return editor


def _recalculate_resumen(editor: dict):
    """Recalcula hoja de resumen con valores pagos y sumas FURIPS por factura."""
    pagos = editor.get("pagos") or {}
    f1_rows = (editor.get("furips1") or {}).get("rows") or []
    f2_rows = (editor.get("furips2") or {}).get("rows") or []

    agg_f1 = {}
    agg_f2 = {}

    for row in f1_rows:
        factura = str(row[config.F1_IDX_FACTURA]).strip() if len(row) > config.F1_IDX_FACTURA else ""
        if not factura:
            continue
        val_f1 = _to_int(row[97] if len(row) > 97 else 0)
        agg_f1[factura] = agg_f1.get(factura, 0) + val_f1

    for row in f2_rows:
        factura = str(row[config.F2_IDX_FACTURA]).strip() if len(row) > config.F2_IDX_FACTURA else ""
        if not factura:
            continue
        val_f2 = _to_int(row[config.F2_IDX_VLR_TOTAL] if len(row) > config.F2_IDX_VLR_TOTAL else 0)
        agg_f2[factura] = agg_f2.get(factura, 0) + val_f2

    # Regla UI solicitada: en resumen solo mostrar facturas presentes en FURIPS1.
    facturas = set(agg_f1.keys())

    resumen_rows = []
    for factura in sorted(f for f in facturas if str(f).strip()):
        p = pagos.get(factura, {})
        vr = _to_int(p.get("valor_reclamado", 0))
        va = _to_int(p.get("valor_aprobado", 0))
        vg = _to_int(p.get("valor_glosado", 0))
        vf1 = _to_int(agg_f1.get(factura, 0))
        vf2 = _to_int(agg_f2.get(factura, 0))
        resumen_rows.append({
            "numero_factura": factura,
            "valor_reclamado": vr,
            "valor_aprobado": va,
            "valor_glosado": vg,
            "valor_furips_1": vf1,
            "valor_furips_2": vf2,
            "diferencia_furips_1": vg - vf1,
            "diferencia_furips_2": vg - vf2,
        })

    editor["resumen_rows"] = resumen_rows
    editor["updated_at"] = datetime.now().isoformat()


def _sheet_payload(sheet: dict) -> dict:
    return {
        "headers": sheet.get("headers", []),
        "rows": sheet.get("rows", []),
        "aux_headers": sheet.get("aux_headers", []),
        "aux_rows": sheet.get("aux_rows", []),
    }


def _workbook_payload(editor: dict) -> dict:
    return {
        "furips1": _sheet_payload(editor.get("furips1") or {}),
        "furips2": _sheet_payload(editor.get("furips2") or {}),
        "resumen": editor.get("resumen_rows") or [],
        "updated_at": editor.get("updated_at"),
        "dirty": bool(editor.get("dirty")),
    }


def _patch_edit_cell(editor: dict, op: dict):
    sheet_name = str(op.get("sheet", "")).strip().lower()
    target = str(op.get("target", "base")).strip().lower()
    row_idx = int(op.get("row", -1))
    col_idx = int(op.get("col", -1))
    value = "" if op.get("value") is None else str(op.get("value"))

    if sheet_name not in ("furips1", "furips2"):
        raise ValueError("sheet invalido")
    sheet = editor[sheet_name]
    rows = sheet.get("rows") or []
    if row_idx < 0 or row_idx >= len(rows):
        raise ValueError("row fuera de rango")

    if target == "base":
        base_cols = len(sheet.get("headers") or [])
        if col_idx < 0 or col_idx >= base_cols:
            raise ValueError("col base fuera de rango")
        # Validacion ligera para columnas numericas criticas FURIPS2
        if sheet_name == "furips2" and col_idx in (
            config.F2_IDX_CANTIDAD,
            config.F2_IDX_VLR_UNIT,
            config.F2_IDX_VLR_TOTAL,
            config.F2_IDX_VLR_RECLAM,
        ):
            if value.strip() and not value.strip().isdigit():
                raise ValueError("valor numerico invalido en FURIPS2")
        rows[row_idx][col_idx] = value
    elif target == "aux":
        aux_headers = sheet.get("aux_headers") or []
        aux_rows = sheet.get("aux_rows") or []
        if col_idx < 0 or col_idx >= len(aux_headers):
            raise ValueError("col auxiliar fuera de rango")
        if row_idx >= len(aux_rows):
            raise ValueError("row auxiliar fuera de rango")
        aux_rows[row_idx][col_idx] = value
    else:
        raise ValueError("target invalido")


def _patch_insert_row(editor: dict, op: dict):
    sheet_name = str(op.get("sheet", "")).strip().lower()
    at = int(op.get("at", -1))
    if sheet_name not in ("furips1", "furips2"):
        raise ValueError("sheet invalido")

    sheet = editor[sheet_name]
    rows = sheet.get("rows") or []
    aux_rows = sheet.get("aux_rows") or []
    base_cols = len(sheet.get("headers") or [])
    aux_cols = len(sheet.get("aux_headers") or [])

    insert_at = len(rows) if at < 0 or at > len(rows) else at
    rows.insert(insert_at, ["" for _ in range(base_cols)])
    aux_rows.insert(insert_at, ["" for _ in range(aux_cols)])


def _patch_insert_aux_col(editor: dict, op: dict):
    sheet_name = str(op.get("sheet", "")).strip().lower()
    name = str(op.get("name") or "").strip() or "Columna Auxiliar"
    if sheet_name not in ("furips1", "furips2"):
        raise ValueError("sheet invalido")

    sheet = editor[sheet_name]
    aux_headers = sheet.get("aux_headers") or []
    aux_rows = sheet.get("aux_rows") or []
    aux_headers.append(name)
    for r in aux_rows:
        r.append("")


def _patch_move_row(editor: dict, op: dict):
    sheet_name = str(op.get("sheet", "")).strip().lower()
    from_idx = int(op.get("from", -1))
    to_idx = int(op.get("to", -1))

    if sheet_name not in ("furips1", "furips2"):
        raise ValueError("sheet invalido")

    sheet = editor[sheet_name]
    rows = sheet.get("rows") or []
    aux_rows = sheet.get("aux_rows") or []

    if from_idx < 0 or from_idx >= len(rows):
        raise ValueError("fila origen fuera de rango")
    if to_idx < 0 or to_idx >= len(rows):
        raise ValueError("fila destino fuera de rango")
    if from_idx == to_idx:
        return

    row = rows.pop(from_idx)
    aux = aux_rows.pop(from_idx)
    rows.insert(to_idx, row)
    aux_rows.insert(to_idx, aux)


def _csv_text_from_rows(rows: list[list[str]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL)
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


# ─────────────────────────────────────────────────────────────────────
# RUTAS HTML
# ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/editor/<job_id>")
def editor(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return render_template("editor.html", job_id=job_id, error="Job no encontrado")
    return render_template("editor.html", job_id=job_id, error=None)


# ─────────────────────────────────────────────────────────────────────
# API: SISTEMA
# ─────────────────────────────────────────────────────────────────────

@app.route("/api/status")
def api_status():
    return jsonify({"ok": True, "version": "4.0", "ts": datetime.now().isoformat()})


@app.route("/api/test-db")
def api_test_db():
    resultado = probar_conexion()
    return jsonify(resultado)


# ─────────────────────────────────────────────────────────────────────
# API: UPLOAD + PROCESO
# ─────────────────────────────────────────────────────────────────────

@app.route("/api/upload", methods=["POST"])
def api_upload():
    """
    Recibe los tres archivos y los guarda en uploads/.
    Retorna las rutas internas para usar en /api/process.
    """
    archivos_requeridos = ["furips1", "furips2", "excel"]
    for nombre in archivos_requeridos:
        if nombre not in request.files:
            return jsonify({"ok": False, "error": f"Falta el archivo '{nombre}'"}), 400

    job_id = str(uuid.uuid4())[:8]
    rutas  = {}

    for nombre in archivos_requeridos:
        archivo = request.files[nombre]
        if not archivo.filename:
            return jsonify({"ok": False, "error": f"Archivo '{nombre}' sin nombre"}), 400
        if not _ext_valida(archivo.filename):
            return jsonify({"ok": False, "error": f"Extensión no permitida para '{nombre}'"}), 400

        ext          = os.path.splitext(secure_filename(archivo.filename))[1].lower()
        nombre_dest  = f"{nombre}_{job_id}{ext}"
        ruta         = _guardar_upload(archivo, nombre_dest)
        rutas[nombre] = ruta

    # Cruce automatico Excel -> FURIPS1: Numero Radicacion por Numero Factura
    mapa_radic = _leer_radicaciones_por_factura(rutas.get("excel"))
    cruces_aplicados = _aplicar_cruce_radicacion_furips1(rutas.get("furips1"), mapa_radic)

    # --- Cargar Facturas PDF (Opcional) ---
    job_invoice_dir = os.path.join(config.INVOICE_DIR, job_id)
    os.makedirs(job_invoice_dir, exist_ok=True)
    
    pdfs = request.files.getlist('facturas_pdf')
    conteo_pdfs = 0
    for pdf in pdfs:
        if pdf and pdf.filename.lower().endswith('.pdf'):
            nombre_seguro = secure_filename(pdf.filename)
            pdf.save(os.path.join(job_invoice_dir, nombre_seguro))
            conteo_pdfs += 1

    with jobs_lock:
        jobs[job_id] = {
            "status":     "uploaded",
            "logs":       [],
            "result":     None,
            "error":      None,
            "created_at": datetime.now().isoformat(),
            "rutas":      rutas,
            "invoice_dir": job_invoice_dir,
            "cruce_radicacion": {
                "facturas_con_radicacion": len(mapa_radic),
                "filas_actualizadas_furips1": cruces_aplicados,
            },
        }

    return jsonify({
        "ok": True,
        "job_id": job_id,
        "rutas": {k: os.path.basename(v) for k, v in rutas.items()},
        "cruce_radicacion": {
            "facturas_con_radicacion": len(mapa_radic),
            "filas_actualizadas_furips1": cruces_aplicados,
        },
    })


@app.route("/api/process/<job_id>", methods=["POST"])
def api_process(job_id: str):
    """Inicia el pipeline en un hilo de fondo."""
    with jobs_lock:
        job = jobs.get(job_id)

    if not job:
        return jsonify({"ok": False, "error": "Job no encontrado"}), 404
    if job["status"] == "running":
        return jsonify({"ok": False, "error": "Ya está en ejecución"}), 409
    if job["status"] != "reacondicionado":
        return jsonify({"ok": False, "error": "Primero debes ejecutar el reacondicionamiento"}), 409

    with jobs_lock:
        jobs[job_id]["status"] = "running"
        jobs[job_id]["logs"]   = []

    rutas = job["rutas"]
    rutas_reac = job.get("rutas_reacondicionadas") or {}
    ruta_furips1_proc = rutas_reac.get("furips1", rutas["furips1"])
    ruta_furips2_proc = rutas_reac.get("furips2", rutas["furips2"])

    def _run():
        inicio = time.perf_counter()
        inicio_auditoria = time.perf_counter()
        def log_fn(msg: str, nivel: str = "INFO"):
            _agregar_log(job_id, msg, nivel)

        pipeline = AuditorPipeline(logger_cb=log_fn)
        try:
            # Sincronizar con la firma: ruta_excel, ruta_furips1, ruta_furips2, salida_dir
            resultado = pipeline.ejecutar(
                ruta_excel   = rutas["excel"],
                ruta_furips1 = ruta_furips1_proc,
                ruta_furips2 = ruta_furips2_proc,
                salida_dir   = config.OUTPUT_DIR,
                job_id       = job_id,
                invoice_dir  = job.get("invoice_dir")
            )

            reporte_excel = resultado.get("reporte_excel")
            furips2_corregido = resultado.get("furips2_corregido")
            if reporte_excel and furips2_corregido and os.path.exists(reporte_excel) and os.path.exists(furips2_corregido):
                safe_report = os.path.abspath(os.path.join(config.OUTPUT_DIR, f"reporte_auditoria_final_{job_id}.xlsx"))
                safe_furips2 = os.path.abspath(os.path.join(config.OUTPUT_DIR, f"FURIPS2_corregido_final_{job_id}.txt"))

                resultado_safe = reforzar_post_2108_v2(
                    report_path=reporte_excel,
                    furips2_corr_path=furips2_corregido,
                    furips2_orig_path=rutas["furips2"],
                    furips2_reac_path=ruta_furips2_proc,
                    facturas_zip_path=job.get("invoice_dir"),
                    out_report_path=safe_report,
                    out_furips2_path=safe_furips2,
                    mode="seguro",
                    log_fn=lambda msg: log_fn(msg, "INFO"),
                )

                resultado["reporte_excel_base"] = resultado.get("reporte_excel")
                resultado["furips2_corregido_base"] = resultado.get("furips2_corregido")
                resultado["reporte_excel"] = resultado_safe.get("reporte_post")
                resultado["furips2_corregido"] = resultado_safe.get("furips2_post")
                resultado["post_auditoria_2108_segura"] = resultado_safe

                resumen = resultado.get("resumen") or {}
                resumen["glosas_exitosas"] = resultado_safe.get("glosas_exitosas_finales", resumen.get("glosas_exitosas"))
                resumen["glosas_fallidas"] = resultado_safe.get("glosas_fallidas_finales", resumen.get("glosas_fallidas"))
                resumen["errores_validacion"] = resultado_safe.get("glosas_fallidas_finales", resumen.get("errores_validacion"))
                resumen["lineas_corregidas"] = max(
                    int(resumen.get("lineas_corregidas") or 0),
                    int(resultado_safe.get("bloques_transformados_promovidos") or 0),
                )
                resumen["archivos_generados"] = os.path.basename(resultado_safe.get("furips2_post", resumen.get("archivos_generados", "")))
                resultado["stats"] = resumen
            duracion_auditoria_seg = round(time.perf_counter() - inicio_auditoria, 2)
            duracion_auditoria_humana = resultado.get("duracion_humana") or _formatear_duracion(duracion_auditoria_seg)
            with jobs_lock:
                jobs[job_id]["status"] = "completed"
                jobs[job_id]["result"] = resultado
                jobs[job_id]["result"]["duracion_segundos"] = resultado.get("duracion_segundos") or duracion_auditoria_seg
                jobs[job_id]["result"]["duracion_humana"] = duracion_auditoria_humana
                jobs[job_id]["result"]["duracion_segundos_auditoria"] = duracion_auditoria_seg
                jobs[job_id]["result"]["duracion_humana_auditoria"] = duracion_auditoria_humana
                jobs[job_id]["result"]["duracion_humana_total_job"] = _formatear_duracion(time.perf_counter() - inicio)
            log_fn(f"[AUDITORIA] Este proceso se demoro {duracion_auditoria_humana}")
        except Exception as e:
            log_fn(f"ERROR CRÍTICO: {e}", "ERROR")
            with jobs_lock:
                jobs[job_id]["status"] = "error"
                jobs[job_id]["error"]  = str(e)

    hilo = threading.Thread(target=_run, daemon=True)
    hilo.start()
    return jsonify({"ok": True, "job_id": job_id, "mensaje": "Proceso iniciado"})


@app.route("/api/reacondicionar/<job_id>", methods=["POST"])
def api_reacondicionar(job_id: str):
    """Ejecuta el reacondicionamiento previo de FURIPS1/FURIPS2 usando Excel ADRES."""
    with jobs_lock:
        job = jobs.get(job_id)

    if not job:
        return jsonify({"ok": False, "error": "Job no encontrado"}), 404
    if job["status"] in ("reacondicionando", "running"):
        return jsonify({"ok": False, "error": "El job ya está en ejecución"}), 409

    with jobs_lock:
        jobs[job_id]["status"] = "reacondicionando"
        jobs[job_id]["logs"] = []

    rutas = job["rutas"]
    body = request.get_json(silent=True) or {}
    modo_target = str(body.get("modo_target") or body.get("modo") or "glosado").strip().lower()

    def _run_reacond():
        inicio = time.perf_counter()
        def log_fn(msg: str, nivel: str = "INFO"):
            _agregar_log(job_id, msg, nivel)

        try:
            resultado_reac = reacondicionar_desde_excel(
                ruta_excel=rutas["excel"],
                ruta_furips1=rutas["furips1"],
                ruta_furips2=rutas["furips2"],
                salida_dir=config.OUTPUT_DIR,
                job_id=job_id,
                modo_target=modo_target,
                logger_cb=log_fn,
            )

            ruta_rep_reac = os.path.abspath(
                os.path.join(config.OUTPUT_DIR, f"reporte_reacondicionamiento_{job_id}.xlsx")
            )
            ruta_rep_reac = generar_reporte_reacondicionamiento(
                resultado_reac.get("resumen_facturas", []),
                ruta_rep_reac,
                resultado_reac.get("resumen_control", {}),
            )

            with jobs_lock:
                jobs[job_id]["status"] = "reacondicionado"
                jobs[job_id]["rutas_reacondicionadas"] = {
                    "furips1": resultado_reac.get("furips1_reacondicionado"),
                    "furips2": resultado_reac.get("furips2_reacondicionado"),
                }
                jobs[job_id]["preprocess_result"] = {
                    **resultado_reac,
                    "reporte_reacondicionamiento": ruta_rep_reac,
                    "duracion_humana": resultado_reac.get("duracion_humana") or _formatear_duracion(time.perf_counter() - inicio),
                }

            log_fn(f"[REACOND] Reacondicionamiento terminado. Ya puedes iniciar auditoria. Tiempo total: {resultado_reac.get('duracion_humana') or _formatear_duracion(time.perf_counter() - inicio)}")
        except Exception as e:
            log_fn(f"[REACOND] ERROR CRITICO: {e}", "ERROR")
            with jobs_lock:
                jobs[job_id]["status"] = "error"
                jobs[job_id]["error"] = str(e)

    hilo = threading.Thread(target=_run_reacond, daemon=True)
    hilo.start()
    return jsonify({"ok": True, "job_id": job_id, "mensaje": "Reacondicionamiento iniciado"})


# ─────────────────────────────────────────────────────────────────────
# API: PROGRESO (Server-Sent Events)
# ─────────────────────────────────────────────────────────────────────

@app.route("/api/progress/<job_id>")
def api_progress(job_id: str):
    """
    Stream de eventos en tiempo real con los logs del pipeline.
    El cliente escucha con EventSource en JavaScript.
    """
    def generar():
        ultimo_idx   = 0
        max_inactividad = 60 * 60 * 2
        ultimo_movimiento = time.time()

        while True:
            if time.time() - ultimo_movimiento > max_inactividad:
                yield f"data: {json.dumps({'done': True, 'timeout': True})}\n\n"
                break

            with jobs_lock:
                job = jobs.get(job_id)

            if not job:
                yield f"data: {json.dumps({'error': 'Job no encontrado'})}\n\n"
                break

            logs_nuevos = job["logs"][ultimo_idx:]
            for log in logs_nuevos:
                yield f"data: {json.dumps(log)}\n\n"
                ultimo_idx += 1
                ultimo_movimiento = time.time()

            if job["status"] in ("completed", "error"):
                payload = {
                    "done":   True,
                    "status": job["status"],
                    "result": job.get("result"),
                    "error":  job.get("error"),
                }
                yield f"data: {json.dumps(payload)}\n\n"
                break

            if job["status"] == "reacondicionado":
                payload = {
                    "done": True,
                    "status": job["status"],
                    "result": job.get("preprocess_result"),
                    "error": job.get("error"),
                }
                yield f"data: {json.dumps(payload)}\n\n"
                break

            time.sleep(0.4)

    return Response(
        stream_with_context(generar()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":    "no-cache",
            "X-Accel-Buffering": "no",
            "Connection":       "keep-alive",
        },
    )


# ─────────────────────────────────────────────────────────────────────
# API: DESCARGA DE ARCHIVOS
# ─────────────────────────────────────────────────────────────────────

@app.route("/api/download/<job_id>/<file_type>")
def api_download(job_id: str, file_type: str):
    """
    Descarga el FURIPS 2 corregido ('furips2') o el reporte Excel ('reporte').
    """
    with jobs_lock:
        job = jobs.get(job_id)

    if not job:
        return jsonify({"ok": False, "error": "Resultado no disponible"}), 404

    tipos_pre = {"furips1_reac", "furips2_reac", "reporte_reac"}
    if file_type in tipos_pre and job["status"] not in ("reacondicionado", "running", "completed"):
        return jsonify({"ok": False, "error": "Reacondicionamiento no disponible"}), 404

    if file_type not in tipos_pre and job["status"] != "completed":
        return jsonify({"ok": False, "error": "Resultado no disponible"}), 404

    resultado = job.get("result", {})
    preprocess = job.get("preprocess_result", {})

    if file_type == "furips2":
        ruta = resultado.get("furips2_corregido")
    elif file_type == "reporte":
        ruta = resultado.get("reporte_excel")
    elif file_type == "furips1_reac":
        ruta = resultado.get("furips1_corregido") or preprocess.get("furips1_reacondicionado")
    elif file_type == "furips2_reac":
        ruta = preprocess.get("furips2_reacondicionado")
    elif file_type == "reporte_reac":
        ruta = preprocess.get("reporte_reacondicionamiento")
    else:
        return jsonify({"ok": False, "error": "Tipo de archivo desconocido"}), 400

    if not ruta or not os.path.isfile(ruta):
        return jsonify({"ok": False, "error": "Archivo no encontrado en disco"}), 404

    extension = os.path.splitext(ruta)[1]
    download_names = {
        "furips2": f"FURIPS2_corregido_final_{job_id}{extension}",
        "reporte": f"reporte_auditoria_final_{job_id}{extension}",
        "furips1_reac": f"FURIPS1_final_{job_id}{extension}",
    }

    return send_file(
        ruta,
        as_attachment=True,
        download_name=download_names.get(file_type, os.path.basename(ruta)),
    )


@app.route("/api/jobs")
def api_jobs():
    """Lista todos los jobs con su estado."""
    with jobs_lock:
        resumen = [
            {
                "job_id":     jid,
                "status":     j["status"],
                "created_at": j["created_at"],
                "log_count":  len(j["logs"]),
            }
            for jid, j in jobs.items()
        ]
    return jsonify(resumen)


@app.route("/api/editor/<job_id>/workbook")
def api_editor_workbook(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"ok": False, "error": "Job no encontrado"}), 404
        try:
            editor = _build_editor(job)
        except Exception as e:
            return jsonify({"ok": False, "error": f"No se pudo construir editor: {e}"}), 500
        payload = _workbook_payload(editor)
    return jsonify({"ok": True, "workbook": payload})


@app.route("/api/editor/<job_id>/patch", methods=["POST"])
def api_editor_patch(job_id: str):
    body = request.get_json(silent=True) or {}
    ops = body.get("ops") or []
    if not isinstance(ops, list) or not ops:
        return jsonify({"ok": False, "error": "Debes enviar una lista 'ops'"}), 400

    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"ok": False, "error": "Job no encontrado"}), 404

        editor = _build_editor(job)
        try:
            for op in ops:
                tipo = str(op.get("type", "")).strip().lower()
                if tipo == "edit_cell":
                    _patch_edit_cell(editor, op)
                elif tipo == "insert_row":
                    _patch_insert_row(editor, op)
                elif tipo == "insert_aux_col":
                    _patch_insert_aux_col(editor, op)
                elif tipo == "move_row":
                    _patch_move_row(editor, op)
                else:
                    raise ValueError(f"Operacion no soportada: {tipo}")

            _recalculate_resumen(editor)
            editor["dirty"] = True
        except Exception as e:
            return jsonify({"ok": False, "error": str(e)}), 400

        payload = _workbook_payload(editor)

    return jsonify({"ok": True, "workbook": payload})


@app.route("/api/editor/<job_id>/recalculate", methods=["POST"])
def api_editor_recalculate(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"ok": False, "error": "Job no encontrado"}), 404
        editor = _build_editor(job)
        _recalculate_resumen(editor)
        payload = _workbook_payload(editor)
    return jsonify({"ok": True, "workbook": payload})


@app.route("/api/editor/<job_id>/export")
def api_editor_export(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"ok": False, "error": "Job no encontrado"}), 404
        editor = _build_editor(job)
        rows_f1 = ((editor.get("furips1") or {}).get("rows") or [])
        rows_f2 = ((editor.get("furips2") or {}).get("rows") or [])

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"FURIPS1_editado_{job_id}.txt", _csv_text_from_rows(rows_f1))
        zf.writestr(f"FURIPS2_editado_{job_id}.txt", _csv_text_from_rows(rows_f2))

    buffer.seek(0)
    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"FURIPS_editados_{job_id}.zip",
        mimetype="application/zip",
    )


# ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 50)
    print("  AUDITOR FURIPS ADRES V4.0")
    print("  http://localhost:5050")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5050, debug=True, threaded=True, use_reloader=False)
