"""
Servidor Flask — AUDITOR FURIPS ADRES V4.0.
Expone la interfaz web y la API REST para gestionar el proceso de auditoría.
"""
import os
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
from werkzeug.utils import secure_filename

import config
from pipeline import AuditorPipeline
from database.db_connector import probar_conexion
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.post_reforzar_2108_v2 import reforzar_post_2108_v2
from reports.excel_reporter import generar_reporte_reacondicionamiento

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
            "invoice_dir": job_invoice_dir
        }

    return jsonify({"ok": True, "job_id": job_id, "rutas": {k: os.path.basename(v) for k, v in rutas.items()}})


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


# ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 50)
    print("  AUDITOR FURIPS ADRES V4.0")
    print("  http://localhost:5050")
    print("=" * 50)
    app.run(host="0.0.0.0", port=5050, debug=True, threaded=True, use_reloader=False)
