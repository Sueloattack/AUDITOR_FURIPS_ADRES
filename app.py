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

    with jobs_lock:
        jobs[job_id]["status"] = "running"
        jobs[job_id]["logs"]   = []

    rutas = job["rutas"]

    def _run():
        def log_fn(msg: str, nivel: str = "INFO"):
            _agregar_log(job_id, msg, nivel)

        pipeline = AuditorPipeline(logger_cb=log_fn)
        try:
            # Sincronizar con la firma: ruta_excel, ruta_furips1, ruta_furips2, salida_dir
            resultado = pipeline.ejecutar(
                ruta_excel   = rutas["excel"],
                ruta_furips1 = rutas["furips1"],
                ruta_furips2 = rutas["furips2"],
                salida_dir   = config.OUTPUT_DIR,
                job_id       = job_id,
                invoice_dir  = job.get("invoice_dir")
            )
            with jobs_lock:
                jobs[job_id]["status"] = "completed"
                jobs[job_id]["result"] = resultado
        except Exception as e:
            log_fn(f"ERROR CRÍTICO: {e}", "ERROR")
            with jobs_lock:
                jobs[job_id]["status"] = "error"
                jobs[job_id]["error"]  = str(e)

    hilo = threading.Thread(target=_run, daemon=True)
    hilo.start()
    return jsonify({"ok": True, "job_id": job_id, "mensaje": "Proceso iniciado"})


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
        max_espera   = 300   # timeout 5 min
        tiempo_inicio = time.time()

        while True:
            if time.time() - tiempo_inicio > max_espera:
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

            if job["status"] in ("completed", "error"):
                payload = {
                    "done":   True,
                    "status": job["status"],
                    "result": job.get("result"),
                    "error":  job.get("error"),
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

    if not job or job["status"] != "completed":
        return jsonify({"ok": False, "error": "Resultado no disponible"}), 404

    resultado = job.get("result", {})
    if file_type == "furips2":
        ruta = resultado.get("furips2_corregido")
    elif file_type == "reporte":
        ruta = resultado.get("reporte_excel")
    else:
        return jsonify({"ok": False, "error": "Tipo de archivo desconocido"}), 400

    if not ruta or not os.path.isfile(ruta):
        return jsonify({"ok": False, "error": "Archivo no encontrado en disco"}), 404

    return send_file(ruta, as_attachment=True, download_name=os.path.basename(ruta))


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
    app.run(host="0.0.0.0", port=5050, debug=True, threaded=True)
