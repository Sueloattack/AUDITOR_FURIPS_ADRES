"""
ESQUEMA FURIPS 1 — ADN del Software
Basado en el Anexo Técnico ADRES.
FURIPS1 tiene 102 campos separados por coma.
Los índices son 0-based (Campo N del PDF → índice N-1 en Python).
"""

# ─── Campos clave (los que el sistema realmente usa) ─────────────────
IDX_FACTURA      = 2    # Campo 3  del PDF → numero_factura
IDX_FECHA_EGRESO = 81   # Campo 82 del PDF → fecha_egreso (formato YYYYMMDD)
NUM_COLUMNAS     = 102

# ─── Schema completo ─────────────────────────────────────────────────
ESQUEMA = {}

# Inicializar todos los campos como genéricos
for i in range(NUM_COLUMNAS):
    ESQUEMA[i] = {"nombre": f"campo_{i+1}", "longitud_max": 50, "tipo": "alfanumerico"}

# Sobrescribir con campos conocidos del Anexo Técnico ADRES
ESQUEMA[0]  = {"nombre": "numero_cuenta",               "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[1]  = {"nombre": "codigo_prestador",            "longitud_max": 12,  "tipo": "alfanumerico"}
ESQUEMA[2]  = {"nombre": "numero_factura",              "longitud_max": 20,  "tipo": "alfanumerico"}   # KEY
ESQUEMA[3]  = {"nombre": "fecha_expedicion_factura",    "longitud_max": 8,   "tipo": "fecha"}
ESQUEMA[4]  = {"nombre": "cod_departamento",            "longitud_max": 2,   "tipo": "numerico"}
ESQUEMA[5]  = {"nombre": "cod_municipio",               "longitud_max": 3,   "tipo": "numerico"}
ESQUEMA[6]  = {"nombre": "cod_zona",                    "longitud_max": 1,   "tipo": "numerico"}
ESQUEMA[7]  = {"nombre": "tipo_identificacion",         "longitud_max": 2,   "tipo": "alfanumerico"}
ESQUEMA[8]  = {"nombre": "numero_identificacion",       "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[9]  = {"nombre": "tipo_usuario",                "longitud_max": 1,   "tipo": "numerico"}
ESQUEMA[10] = {"nombre": "primer_apellido",             "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[11] = {"nombre": "segundo_apellido",            "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[12] = {"nombre": "primer_nombre",               "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[13] = {"nombre": "segundo_nombre",              "longitud_max": 20,  "tipo": "alfanumerico"}
ESQUEMA[14] = {"nombre": "fecha_nacimiento",            "longitud_max": 8,   "tipo": "fecha"}
ESQUEMA[15] = {"nombre": "sexo",                        "longitud_max": 1,   "tipo": "alfanumerico"}
ESQUEMA[16] = {"nombre": "cod_pais",                    "longitud_max": 3,   "tipo": "alfanumerico"}
ESQUEMA[17] = {"nombre": "dir_residencia",              "longitud_max": 50,  "tipo": "alfanumerico"}
ESQUEMA[18] = {"nombre": "telefono",                    "longitud_max": 10,  "tipo": "alfanumerico"}
ESQUEMA[19] = {"nombre": "zona_residencia",             "longitud_max": 1,   "tipo": "numerico"}
ESQUEMA[20] = {"nombre": "cod_aseguradora",             "longitud_max": 6,   "tipo": "alfanumerico"}
ESQUEMA[21] = {"nombre": "tipo_regimen",                "longitud_max": 1,   "tipo": "numerico"}
ESQUEMA[22] = {"nombre": "cod_modalidad_contratacion",  "longitud_max": 2,   "tipo": "numerico"}
ESQUEMA[23] = {"nombre": "cod_cobertura_especial",      "longitud_max": 3,   "tipo": "alfanumerico"}
ESQUEMA[24] = {"nombre": "numero_autorizacion",         "longitud_max": 30,  "tipo": "alfanumerico"}
ESQUEMA[25] = {"nombre": "fecha_inicio_atencion",       "longitud_max": 8,   "tipo": "fecha"}
ESQUEMA[26] = {"nombre": "hora_inicio_atencion",        "longitud_max": 4,   "tipo": "alfanumerico"}
ESQUEMA[27] = {"nombre": "causa_externa",               "longitud_max": 2,   "tipo": "numerico"}
ESQUEMA[28] = {"nombre": "cod_dx_principal",            "longitud_max": 6,   "tipo": "alfanumerico"}
ESQUEMA[29] = {"nombre": "cod_dx_relacionado1",         "longitud_max": 6,   "tipo": "alfanumerico"}
ESQUEMA[30] = {"nombre": "cod_dx_relacionado2",         "longitud_max": 6,   "tipo": "alfanumerico"}
ESQUEMA[31] = {"nombre": "cod_dx_relacionado3",         "longitud_max": 6,   "tipo": "alfanumerico"}
ESQUEMA[32] = {"nombre": "tipo_dx_principal",           "longitud_max": 1,   "tipo": "alfanumerico"}
ESQUEMA[81] = {"nombre": "fecha_egreso",                "longitud_max": 8,   "tipo": "fecha",          "formato": "YYYYMMDD"}  # KEY
ESQUEMA[82] = {"nombre": "causa_egreso",                "longitud_max": 1,   "tipo": "numerico"}
ESQUEMA[83] = {"nombre": "cod_dx_egreso",               "longitud_max": 6,   "tipo": "alfanumerico"}

def get_nombre(idx: int) -> str:
    """Retorna el nombre del campo por índice."""
    return ESQUEMA.get(idx, {}).get("nombre", f"campo_{idx+1}")

def get_longitud_max(idx: int) -> int:
    """Retorna la longitud máxima permitida para el campo."""
    return ESQUEMA.get(idx, {}).get("longitud_max", 50)

def extraer_año_egreso(fecha_egreso_str: str) -> str | None:
    """
    Extrae el año de un campo fecha_egreso.
    Soporta formatos: DD/MM/YYYY, YYYY-MM-DD, YYYY/MM/DD, YYYYMMDD.
    """
    if not fecha_egreso_str or not str(fecha_egreso_str).strip():
        return None
    
    val = str(fecha_egreso_str).strip()
    
    # Caso 1: Tiene separadores (/, -)
    if "/" in val or "-" in val:
        parts = val.replace("-", "/").split("/")
        # Buscar la parte que tiene 4 dígitos (comúnmente el año)
        for p in parts:
            if len(p) == 4 and p.isdigit():
                return p
        # Si no hay de 4, pero la última tiene 2, podría ser YY? Mejor fallar o asumir actual.
    
    # Caso 2: Solo números (YYYYMMDD)
    clean = "".join(filter(str.isdigit, val))
    if len(clean) == 8:
        # Por estándar ADRES suele ser YYYYMMDD
        return clean[:4]
    elif len(clean) == 4:
        return clean

    return None
