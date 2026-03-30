"""
ESQUEMA FURIPS 2 — ADN del Software
Basado en el Anexo Técnico ADRES, Sección 3.5.
FURIPS2 tiene exactamente 9 campos separados por coma.
"""

NUM_COLUMNAS = 9

# ─── Índices (0-based) ───────────────────────────────────────────────
IDX_FACTURA      = 0
IDX_CONSECUTIVO  = 1
IDX_TIPO         = 2
IDX_CODIGO       = 3
IDX_DESCRIPCION  = 4
IDX_CANTIDAD     = 5
IDX_VLR_UNIT     = 6
IDX_VLR_TOTAL    = 7
IDX_VLR_RECLAM   = 8

ESQUEMA = {
    0: {
        "nombre": "numero_factura",
        "longitud_max": 20,
        "tipo": "alfanumerico",
        "requerido": True,
    },
    1: {
        "nombre": "numero_consecutivo",
        "longitud_max": 20,
        "tipo": "numerico",
        "requerido": True,
    },
    2: {
        "nombre": "tipo_servicio",
        "longitud_max": 1,
        "tipo": "numerico",
        "valores_permitidos": {"1", "2", "3", "4", "5", "6", "7", "8"},
        "requerido": True,
    },
    3: {
        "nombre": "codigo_servicio",
        "longitud_max": 15,
        "tipo": "alfanumerico",
        "requerido": True,
    },
    4: {
        "nombre": "descripcion_elemento",
        "longitud_max": 100,
        "tipo": "alfanumerico",
        "requerido": True,
    },
    5: {
        "nombre": "cantidad",
        "longitud_max": 15,
        "tipo": "numerico_mayor_o_cero",
        "requerido": True,
    },
    6: {
        "nombre": "valor_unitario",
        "longitud_max": 15,
        "tipo": "numerico_sin_decimales",
        "requerido": True,
    },
    7: {
        "nombre": "valor_total_facturado",
        "longitud_max": 15,
        "tipo": "numerico_sin_decimales",
        "requerido": True,
    },
    8: {
        "nombre": "valor_total_reclamado",
        "longitud_max": 15,
        "tipo": "numerico_sin_decimales",
        "requerido": True,
    },
}

# ─── Reglas especiales ADRES Sección 3.5 ─────────────────────────────
# Para la línea del Código Padre:
CODIGO_PADRE_TIPO_SERVICIO = "2"
CODIGO_PADRE_CANTIDAD      = "0"
CODIGO_PADRE_VALORES       = "0"

# Formato estricto de descripción para líneas derivadas
# f"{codigo_padre}-HONORARIOS CIRUJANO-GRUPO-{grupo:02d}"
FORMATO_DESC_CIRUJANO   = "{cod_padre}-HONORARIOS CIRUJANO-GRUPO-{grupo}"
FORMATO_DESC_ANESTESIA  = "{cod_padre}-HONORARIOS ANESTESIA-GRUPO-{grupo}"
FORMATO_DESC_AYUDANTIA  = "{cod_padre}-HONORARIOS AYUDANTIA-GRUPO-{grupo}"
FORMATO_DESC_SALA       = "{cod_padre}-DERECHOS DE SALA-GRUPO-{grupo}"
FORMATO_DESC_MATERIALES = "{cod_padre}-MATERIALES-GRUPO-{grupo}"


def get_nombre(idx: int) -> str:
    return ESQUEMA.get(idx, {}).get("nombre", f"campo_{idx+1}")


def get_longitud_max(idx: int) -> int:
    return ESQUEMA.get(idx, {}).get("longitud_max", 50)


def formatear_descripcion(formato: str, cod_padre: str, grupo: int) -> str:
    """Genera la descripción formateada para una línea quirúrgica."""
    desc = formato.format(cod_padre=cod_padre, grupo=f"{grupo:02d}")
    # Truncar si supera 100 chars
    return desc[:100]
