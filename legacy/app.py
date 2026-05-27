"""
Servidor Flask — AUDITOR FURIPS ADRES V4.0.
Expone la interfaz web y la API REST para gestionar el proceso de auditoría.
"""
import os
import re
import uuid
import json
import time
import threading
from datetime import datetime
from flask import (
    Flask, request, jsonify, render_template,
    send_file, Response, stream_with_context
)
from flask_cors import CORS
import pandas as pd
from werkzeug.utils import secure_filename

import config
from pipeline import AuditorPipeline
from database.db_connector import probar_conexion
from services.excel_reader import _encontrar_columna
from services.furips_reacondicionador import reacondicionar_desde_excel
from reports.excel_reporter import generar_reporte_reacondicionamiento
from services.plano_validator import PlanoValidator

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
PATRONES_FACTURA_HOJA1 = [r"factura", r"n[úu]mero.*cuenta", r"cuenta.*cobro", r"num.*fact"]
PATRONES_FACTURA_HOJA2 = [r"n[úu]mero.*factura", r"factura"]


def _ext_valida(filename: str) -> bool:
    return os.path.splitext(filename)[1].lower() in EXTENSIONES_PERMITIDAS


def _guardar_upload(archivo, nombre_destino: str) -> str:
    """Guarda un archivo subido y retorna la ruta."""
    ruta = os.path.join(config.UPLOAD_DIR, nombre_destino)
    archivo.save(ruta)
    return ruta


def _parsear_facturas_objetivo(texto: str) -> list[str]:
    facturas: list[str] = []
    vistos: set[str] = set()
    for token in re.split(r"[\r\n\t,;]+", texto or ""):
        factura = str(token).strip().upper()
        if not factura or factura in vistos:
            continue
        vistos.add(factura)
        facturas.append(factura)
    return facturas


def _filtrar_excel_por_facturas(ruta_excel: str, ruta_salida: str, facturas_objetivo: list[str]) -> dict:
    objetivos = {str(factura).strip().upper() for factura in facturas_objetivo if str(factura).strip()}
    if not objetivos:
        return {
            "ruta_excel": ruta_excel,
            "filas_hoja1": 0,
            "filas_hoja2": 0,
            "facturas_encontradas": 0,
        }

    df1 = pd.read_excel(ruta_excel, sheet_name="Hoja1", dtype=str).fillna("")
    df2 = pd.read_excel(ruta_excel, sheet_name="Hoja2", dtype=str).fillna("")

    col_factura_h1 = _encontrar_columna(df1, PATRONES_FACTURA_HOJA1)
    col_factura_h2 = "Número de Factura" if "Número de Factura" in df2.columns else _encontrar_columna(df2, PATRONES_FACTURA_HOJA2)

    if not col_factura_h1:
        raise RuntimeError("No se encontró la columna de factura en Hoja1 para aplicar el filtro dirigido.")
    if not col_factura_h2:
        raise RuntimeError("No se encontró la columna de factura en Hoja2 para aplicar el filtro dirigido.")

    df1_filtrado = df1[df1[col_factura_h1].astype(str).str.strip().str.upper().isin(objetivos)].copy()
    df2_filtrado = df2[df2[col_factura_h2].astype(str).str.strip().str.upper().isin(objetivos)].copy()

    if df1_filtrado.empty:
        raise RuntimeError("Ninguna de las facturas objetivo aparece en Hoja1 del Excel cargado.")
    if df2_filtrado.empty:
        raise RuntimeError("Ninguna de las facturas objetivo aparece en Hoja2 del Excel cargado.")

    os.makedirs(os.path.dirname(ruta_salida), exist_ok=True)
    with pd.ExcelWriter(ruta_salida, engine="openpyxl") as writer:
        df1_filtrado.to_excel(writer, sheet_name="Hoja1", index=False)
        df2_filtrado.to_excel(writer, sheet_name="Hoja2", index=False)

    facturas_encontradas = set(df1_filtrado[col_factura_h1].astype(str).str.strip().str.upper())
    return {
        "ruta_excel": ruta_salida,
        "filas_hoja1": int(len(df1_filtrado)),
        "filas_hoja2": int(len(df2_filtrado)),
        "facturas_encontradas": int(len(facturas_encontradas)),
    }


def _obtener_ruta_excel_procesado(job_id: str, job: dict, logger_cb=None) -> str:
    facturas_objetivo = job.get("facturas_objetivo") or []
    if not facturas_objetivo:
        return job["rutas"]["excel"]

    ruta_filtrada = job["rutas"].get("excel_filtrado")
    if ruta_filtrada and os.path.isfile(ruta_filtrada):
        return ruta_filtrada

    ruta_filtrada = os.path.join(config.UPLOAD_DIR, f"excel_filtrado_{job_id}.xlsx")
    resultado_filtro = _filtrar_excel_por_facturas(job["rutas"]["excel"], ruta_filtrada, facturas_objetivo)

    with jobs_lock:
        jobs[job_id]["rutas"]["excel_filtrado"] = resultado_filtro["ruta_excel"]
        jobs[job_id]["filtro_facturas_resultado"] = resultado_filtro

    if logger_cb:
        logger_cb(
            "[FILTRO] Excel dirigido generado con "
            f"{resultado_filtro['facturas_encontradas']} facturas, "
            f"{resultado_filtro['filas_hoja1']} filas en Hoja1 y "
            f"{resultado_filtro['filas_hoja2']} filas en Hoja2.",
            "INFO",
        )

    return resultado_filtro["ruta_excel"]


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


# ─────────────────────────────────────────────────────────────────────
# RUTAS HTML
# ─────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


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
    facturas_objetivo = _parsear_facturas_objetivo(request.form.get("facturas_objetivo", ""))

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
            "facturas_objetivo": facturas_objetivo,
        }

    return jsonify({
        "ok": True,
        "job_id": job_id,
        "rutas": {k: os.path.basename(v) for k, v in rutas.items()},
        "facturas_objetivo_count": len(facturas_objetivo),
        "facturas_objetivo": facturas_objetivo,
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
            ruta_excel_proc = _obtener_ruta_excel_procesado(job_id, job, log_fn)
            # Sincronizar con la firma: ruta_excel, ruta_furips1, ruta_furips2, salida_dir
            resultado = pipeline.ejecutar(
                ruta_excel   = ruta_excel_proc,
                ruta_furips1 = ruta_furips1_proc,
                ruta_furips2 = ruta_furips2_proc,
                salida_dir   = config.OUTPUT_DIR,
                job_id       = job_id,
                invoice_dir  = job.get("invoice_dir")
            )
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
    facturas_body = body.get("facturas_objetivo")
    if isinstance(facturas_body, list):
        facturas_objetivo = _parsear_facturas_objetivo("\n".join(str(item) for item in facturas_body))
    else:
        facturas_objetivo = _parsear_facturas_objetivo(str(facturas_body or ""))

    if facturas_objetivo:
        with jobs_lock:
            jobs[job_id]["facturas_objetivo"] = facturas_objetivo
            jobs[job_id]["rutas"].pop("excel_filtrado", None)
            jobs[job_id].pop("filtro_facturas_resultado", None)
        job = jobs[job_id]

    def _run_reacond():
        inicio = time.perf_counter()
        def log_fn(msg: str, nivel: str = "INFO"):
            _agregar_log(job_id, msg, nivel)

        try:
            if facturas_objetivo:
                log_fn(f"[FILTRO] Facturas objetivo recibidas para reacondicionamiento: {len(facturas_objetivo)}", "INFO")
            ruta_excel_proc = _obtener_ruta_excel_procesado(job_id, job, log_fn)
            if ruta_excel_proc == rutas["excel"]:
                log_fn("[FILTRO] Reacondicionamiento usando el Excel original cargado.", "INFO")
            else:
                log_fn(f"[FILTRO] Reacondicionamiento usando Excel dirigido: {os.path.basename(ruta_excel_proc)}", "INFO")
            resultado_reac = reacondicionar_desde_excel(
                ruta_excel=ruta_excel_proc,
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
                    "excel_filtrado": ruta_excel_proc if ruta_excel_proc != rutas["excel"] else None,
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

            if job["status"] == "validated":
                payload = {
                    "done": True,
                    "status": job["status"],
                    "result": job.get("result"),
                    "error": job.get("error"),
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

    resultado = job.get("result") or {}
    preprocess = job.get("preprocess_result") or {}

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


# ============================================================================
# API: VALIDADOR DE PLANOS (Circular 022)
# ============================================================================

@app.route("/api/validar", methods=["POST"])
def api_validar():
    """Recibe FURIPS1, FURIPS2 y opcionalmente PDFs. Ejecuta validacion."""
    archivos_requeridos = ["furips1", "furips2"]
    for nombre in archivos_requeridos:
        if nombre not in request.files:
            return jsonify({"ok": False, "error": f"Falta el archivo '{nombre}'"}), 400

    job_id = str(uuid.uuid4())[:8]
    rutas = {}

    for nombre in archivos_requeridos:
        archivo = request.files[nombre]
        if not archivo.filename:
            return jsonify({"ok": False, "error": f"Archivo '{nombre}' sin nombre"}), 400
        if not archivo.filename.lower().endswith('.txt'):
            return jsonify({"ok": False, "error": f"'{nombre}' debe ser .txt"}), 400

        ext = '.txt'
        nombre_dest = f"val_{nombre}_{job_id}{ext}"
        ruta = _guardar_upload(archivo, nombre_dest)
        rutas[nombre] = ruta

    # Facturas PDF opcionales
    job_invoice_dir = os.path.join(config.INVOICE_DIR, f"val_{job_id}")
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
            "status": "validating",
            "logs": [],
            "result": None,
            "error": None,
            "created_at": datetime.now().isoformat(),
            "rutas": rutas,
            "invoice_dir": job_invoice_dir,
            "facturas_objetivo": [],
        }

    def _run_validacion():
        inicio = time.perf_counter()
        def log_fn(msg: str, nivel: str = "INFO"):
            _agregar_log(job_id, msg, nivel)

        validator = PlanoValidator(logger_cb=log_fn, desde_web=True)
        try:
            resultado = validator.ejecutar(
                ruta_furips1=rutas["furips1"],
                ruta_furips2=rutas["furips2"],
                invoice_dir=job_invoice_dir if conteo_pdfs > 0 else None,
                job_id=job_id,
            )
            with jobs_lock:
                jobs[job_id]["status"] = "validated"
                jobs[job_id]["result"] = resultado
                jobs[job_id]["result"]["duracion_humana"] = resultado.get("duracion_humana") or _formatear_duracion(time.perf_counter() - inicio)
            log_fn(f"[VALIDADOR] Validacion completada en {resultado.get('duracion_humana', 'N/D')}")
        except Exception as e:
            log_fn(f"[VALIDADOR] ERROR: {e}", "ERROR")
            with jobs_lock:
                jobs[job_id]["status"] = "error"
                jobs[job_id]["error"] = str(e)

    hilo = threading.Thread(target=_run_validacion, daemon=True)
    hilo.start()
    return jsonify({"ok": True, "job_id": job_id, "mensaje": "Validacion iniciada"})


@app.route("/api/validar/<job_id>/reporte")
def api_validar_reporte(job_id: str):
    """Descarga el reporte Excel de validacion."""
    with jobs_lock:
        job = jobs.get(job_id)

    if not job or job["status"] != "validated":
        return jsonify({"ok": False, "error": "Validacion no disponible"}), 404

    from reports.validation_reporter import generar_reporte_validacion
    resultado = job.get("result") or {}
    ruta_reporte = os.path.join(config.OUTPUT_DIR, f"reporte_validacion_{job_id}.xlsx")
    try:
        generar_reporte_validacion(resultado, ruta_reporte)
        return send_file(ruta_reporte, as_attachment=True,
                         download_name=f"reporte_validacion_{job_id}.xlsx")
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500



# ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 50)
    print("  AUDITOR FURIPS ADRES V4.0")
    print("  http://localhost:5050")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5050, debug=True, threaded=True, use_reloader=False)
