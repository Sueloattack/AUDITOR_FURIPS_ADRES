import os
from dotenv import load_dotenv

load_dotenv()

# ─── Base de Datos ──────────────────────────────────────────────────
DB_HOST     = os.getenv("DB_HOST", "localhost")
DB_USER     = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME     = os.getenv("DB_NAME", "441")
DB_PORT     = int(os.getenv("DB_PORT", 3306))

# ─── OpenAI ─────────────────────────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL   = os.getenv("OPENAI_MODEL", "gpt-5.4-mini")

# ─── Rutas del sistema ───────────────────────────────────────────────
BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR   = os.path.join(BASE_DIR, "uploads")
BACKUP_DIR   = os.path.join(BASE_DIR, "backups")
OUTPUT_DIR   = os.path.join(BASE_DIR, "outputs")
INVOICE_DIR  = os.path.join(UPLOAD_DIR, "invoices")

# Crear carpetas si no existen
for _d in [UPLOAD_DIR, BACKUP_DIR, OUTPUT_DIR, INVOICE_DIR]:
    os.makedirs(_d, exist_ok=True)

# ─── Configuración de archivos ───────────────────────────────────────
MAX_UPLOAD_MB       = 500          # Límite de subida en MB
FURIPS1_COLUMNAS    = 102
FURIPS2_COLUMNAS    = 9

# ─── Índices clave FURIPS 1 (0-based) ───────────────────────────────
F1_IDX_FACTURA      = 2           # Campo 3  del PDF
F1_IDX_FECHA_EGRESO = 81          # Campo 82 del PDF

# ─── Índices clave FURIPS 2 (0-based) ───────────────────────────────
F2_IDX_FACTURA      = 0           # Campo 1
F2_IDX_CONSECUTIVO  = 1           # Campo 2
F2_IDX_TIPO         = 2           # Campo 3
F2_IDX_CODIGO       = 3           # Campo 4
F2_IDX_DESCRIPCION  = 4           # Campo 5
F2_IDX_CANTIDAD     = 5           # Campo 6
F2_IDX_VLR_UNIT     = 6           # Campo 7
F2_IDX_VLR_TOTAL    = 7           # Campo 8
F2_IDX_VLR_RECLAM   = 8           # Campo 9

# ─── Reglas de validación ────────────────────────────────────────────
LONGITUD_MAX_CODIGO      = 15
LONGITUD_MAX_DESCRIPCION = 100
TIPOS_SERVICIO_VALIDOS   = {"1","2","3","4","5","6","7","8"}
