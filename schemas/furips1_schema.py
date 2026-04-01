"""
ESQUEMA FURIPS 1 — ADN del Software
Basado estrictamente en el Anexo Técnico ADRES (Resolución vigente).
FURIPS1 tiene 102 campos separados por comas.
Los índices son 0-based (Campo N del PDF -> índice N-1 en Python).
"""

# ─── Campos clave (los que el sistema realmente usa para enrutar) ────
IDX_FACTURA      = 2    # Campo 3 del PDF -> numero_factura
IDX_FECHA_EGRESO = 81   # Campo 82 del PDF -> fecha_egreso (Formato DD/MM/AAAA)
NUM_COLUMNAS     = 102

# ─── Schema completo (Los 102 campos del Anexo ADRES) ─────────────────
ESQUEMA = {
    # I. Datos de la reclamación
    0:  {"nombre": "numero_radicado_anterior",           "longitud_max": 10,  "tipo": "alfanumerico"},
    1:  {"nombre": "rgo_respuesta_glosa",                "longitud_max": 1,   "tipo": "numerico"},
    2:  {"nombre": "numero_factura",                     "longitud_max": 20,  "tipo": "alfanumerico"}, # KEY
    3:  {"nombre": "numero_consecutivo_reclamacion",     "longitud_max": 12,  "tipo": "numerico"},
    
    # II. Datos del prestador
    4:  {"nombre": "codigo_habilitacion_prestador",      "longitud_max": 12,  "tipo": "numerico"},
    
    # III. Datos de la víctima
    5:  {"nombre": "primer_apellido_victima",            "longitud_max": 20,  "tipo": "alfanumerico"},
    6:  {"nombre": "segundo_apellido_victima",           "longitud_max": 30,  "tipo": "alfanumerico"},
    7:  {"nombre": "primer_nombre_victima",              "longitud_max": 20,  "tipo": "alfanumerico"},
    8:  {"nombre": "segundo_nombre_victima",             "longitud_max": 30,  "tipo": "alfanumerico"},
    9:  {"nombre": "tipo_documento_victima",             "longitud_max": 2,   "tipo": "alfanumerico"},
    10: {"nombre": "numero_documento_victima",           "longitud_max": 16,  "tipo": "alfanumerico"},
    11: {"nombre": "fecha_nacimiento_victima",           "longitud_max": 10,  "tipo": "fecha"},
    12: {"nombre": "fecha_fallecimiento",                "longitud_max": 10,  "tipo": "fecha"},
    13: {"nombre": "sexo_victima",                       "longitud_max": 1,   "tipo": "alfanumerico"},
    14: {"nombre": "direccion_residencia_victima",       "longitud_max": 100, "tipo": "alfanumerico"},
    15: {"nombre": "cod_departamento_residencia_victima","longitud_max": 2,   "tipo": "numerico"},
    16: {"nombre": "cod_municipio_residencia_victima",   "longitud_max": 3,   "tipo": "numerico"},
    17: {"nombre": "telefono_victima",                   "longitud_max": 10,  "tipo": "alfanumerico"},
    18: {"nombre": "condicion_victima",                  "longitud_max": 1,   "tipo": "numerico"},
    
    # IV. Datos del sitio del evento
    19: {"nombre": "naturaleza_evento",                  "longitud_max": 2,   "tipo": "numerico"},
    20: {"nombre": "descripcion_otro_evento",            "longitud_max": 25,  "tipo": "alfanumerico"},
    21: {"nombre": "direccion_ocurrencia_evento",        "longitud_max": 100, "tipo": "alfanumerico"},
    22: {"nombre": "fecha_ocurrencia_evento",            "longitud_max": 10,  "tipo": "fecha"},
    23: {"nombre": "hora_ocurrencia_evento",             "longitud_max": 5,   "tipo": "hora"},
    24: {"nombre": "cod_departamento_ocurrencia_evento", "longitud_max": 2,   "tipo": "numerico"},
    25: {"nombre": "cod_municipio_ocurrencia_evento",    "longitud_max": 3,   "tipo": "numerico"},
    26: {"nombre": "zona_ocurrencia_evento",             "longitud_max": 1,   "tipo": "alfanumerico"},
    
    # V. Vehículo involucrado
    27: {"nombre": "estado_aseguramiento",               "longitud_max": 1,   "tipo": "numerico"},
    28: {"nombre": "marca_vehiculo",                     "longitud_max": 15,  "tipo": "alfanumerico"},
    29: {"nombre": "placa_vehiculo",                     "longitud_max": 10,  "tipo": "alfanumerico"},
    30: {"nombre": "tipo_vehiculo",                      "longitud_max": 1,   "tipo": "numerico"},
    31: {"nombre": "codigo_aseguradora",                 "longitud_max": 6,   "tipo": "numerico"},
    32: {"nombre": "numero_poliza_soat",                 "longitud_max": 20,  "tipo": "alfanumerico"},
    33: {"nombre": "fecha_inicio_vigencia_poliza",       "longitud_max": 10,  "tipo": "fecha"},
    34: {"nombre": "fecha_final_vigencia_poliza",        "longitud_max": 10,  "tipo": "fecha"},
    35: {"nombre": "numero_radicado_siras",              "longitud_max": 20,  "tipo": "alfanumerico"},
    36: {"nombre": "cobro_agotamiento_tope",             "longitud_max": 1,   "tipo": "numerico"},
    
    # VI. Atención de la Víctima
    37: {"nombre": "cod_cups_hospitalizacion",           "longitud_max": 6,   "tipo": "alfanumerico"},
    38: {"nombre": "complejidad_procedimiento_quirurgico","longitud_max": 1,  "tipo": "numerico"},
    39: {"nombre": "cod_cups_quirurgico_principal",      "longitud_max": 6,   "tipo": "alfanumerico"},
    40: {"nombre": "cod_cups_quirurgico_secundario",     "longitud_max": 6,   "tipo": "alfanumerico"},
    41: {"nombre": "se_presto_servicio_uci",             "longitud_max": 1,   "tipo": "numerico"},
    42: {"nombre": "dias_uci_reclamados",                "longitud_max": 2,   "tipo": "numerico"},
    
    # VII. Datos propietario vehículo
    43: {"nombre": "tipo_documento_propietario",         "longitud_max": 2,   "tipo": "alfanumerico"},
    44: {"nombre": "numero_documento_propietario",       "longitud_max": 16,  "tipo": "alfanumerico"},
    45: {"nombre": "primer_apellido_propietario",        "longitud_max": 40,  "tipo": "alfanumerico"},
    46: {"nombre": "segundo_apellido_propietario",       "longitud_max": 30,  "tipo": "alfanumerico"},
    47: {"nombre": "primer_nombre_propietario",          "longitud_max": 20,  "tipo": "alfanumerico"},
    48: {"nombre": "segundo_nombre_propietario",         "longitud_max": 30,  "tipo": "alfanumerico"},
    49: {"nombre": "direccion_residencia_propietario",   "longitud_max": 200, "tipo": "alfanumerico"},
    50: {"nombre": "telefono_propietario",               "longitud_max": 10,  "tipo": "alfanumerico"},
    51: {"nombre": "cod_departamento_propietario",       "longitud_max": 2,   "tipo": "numerico"},
    52: {"nombre": "cod_municipio_propietario",          "longitud_max": 3,   "tipo": "numerico"},
    
    # VIII. Datos del Conductor
    53: {"nombre": "primer_apellido_conductor",          "longitud_max": 20,  "tipo": "alfanumerico"},
    54: {"nombre": "segundo_apellido_conductor",         "longitud_max": 30,  "tipo": "alfanumerico"},
    55: {"nombre": "primer_nombre_conductor",            "longitud_max": 20,  "tipo": "alfanumerico"},
    56: {"nombre": "segundo_nombre_conductor",           "longitud_max": 30,  "tipo": "alfanumerico"},
    57: {"nombre": "tipo_documento_conductor",           "longitud_max": 2,   "tipo": "alfanumerico"},
    58: {"nombre": "numero_documento_conductor",         "longitud_max": 16,  "tipo": "alfanumerico"},
    59: {"nombre": "direccion_residencia_conductor",     "longitud_max": 200, "tipo": "alfanumerico"},
    60: {"nombre": "cod_departamento_conductor",         "longitud_max": 2,   "tipo": "numerico"},
    61: {"nombre": "cod_municipio_conductor",            "longitud_max": 3,   "tipo": "numerico"},
    62: {"nombre": "telefono_conductor",                 "longitud_max": 10,  "tipo": "alfanumerico"},
    
    # IX. Remisión
    63: {"nombre": "tipo_referencia",                    "longitud_max": 1,   "tipo": "numerico"},
    64: {"nombre": "fecha_remision",                     "longitud_max": 10,  "tipo": "fecha"},
    65: {"nombre": "hora_salida",                        "longitud_max": 5,   "tipo": "hora"},
    66: {"nombre": "codigo_habilitacion_remite",         "longitud_max": 12,  "tipo": "numerico"},
    67: {"nombre": "profesional_remite",                 "longitud_max": 60,  "tipo": "alfanumerico"},
    68: {"nombre": "cargo_persona_remite",               "longitud_max": 30,  "tipo": "alfanumerico"},
    69: {"nombre": "fecha_aceptacion",                   "longitud_max": 10,  "tipo": "fecha"},
    70: {"nombre": "hora_aceptacion",                    "longitud_max": 5,   "tipo": "hora"},
    71: {"nombre": "codigo_habilitacion_recibe",         "longitud_max": 12,  "tipo": "numerico"},
    72: {"nombre": "profesional_recibe",                 "longitud_max": 60,  "tipo": "alfanumerico"},
    73: {"nombre": "placa_ambulancia_interinstitucional","longitud_max": 6,   "tipo": "alfanumerico"},
    
    # X. Transporte de la víctima
    74: {"nombre": "placa_ambulancia_primario",          "longitud_max": 6,   "tipo": "alfanumerico"},
    75: {"nombre": "transporte_desde",                   "longitud_max": 40,  "tipo": "alfanumerico"},
    76: {"nombre": "transporte_hasta",                   "longitud_max": 40,  "tipo": "alfanumerico"},
    77: {"nombre": "tipo_servicio_transporte",           "longitud_max": 1,   "tipo": "numerico"},
    78: {"nombre": "zona_recoge_victima",                "longitud_max": 1,   "tipo": "alfanumerico"},
    
    # XI. Certificación de la atención médica
    79: {"nombre": "fecha_ingreso",                      "longitud_max": 10,  "tipo": "fecha"},
    80: {"nombre": "hora_ingreso",                       "longitud_max": 5,   "tipo": "hora"},
    81: {"nombre": "fecha_egreso",                       "longitud_max": 10,  "tipo": "fecha"}, # KEY (Campo 82 en PDF)
    82: {"nombre": "hora_egreso",                        "longitud_max": 5,   "tipo": "hora"},
    83: {"nombre": "cod_dx_principal_ingreso",           "longitud_max": 4,   "tipo": "alfanumerico"},
    84: {"nombre": "cod_dx_asociado1_ingreso",           "longitud_max": 4,   "tipo": "alfanumerico"},
    85: {"nombre": "cod_dx_asociado2_ingreso",           "longitud_max": 4,   "tipo": "alfanumerico"},
    86: {"nombre": "cod_dx_principal_egreso",            "longitud_max": 4,   "tipo": "alfanumerico"},
    87: {"nombre": "cod_dx_asociado1_egreso",            "longitud_max": 4,   "tipo": "alfanumerico"},
    88: {"nombre": "cod_dx_asociado2_egreso",            "longitud_max": 4,   "tipo": "alfanumerico"},
    
    # XII. Datos del médico tratante
    89: {"nombre": "primer_apellido_medico",             "longitud_max": 20,  "tipo": "alfanumerico"},
    90: {"nombre": "segundo_apellido_medico",            "longitud_max": 30,  "tipo": "alfanumerico"},
    91: {"nombre": "primer_nombre_medico",               "longitud_max": 20,  "tipo": "alfanumerico"},
    92: {"nombre": "segundo_nombre_medico",              "longitud_max": 30,  "tipo": "alfanumerico"},
    93: {"nombre": "tipo_documento_medico",              "longitud_max": 2,   "tipo": "alfanumerico"},
    94: {"nombre": "numero_documento_medico",            "longitud_max": 16,  "tipo": "alfanumerico"},
    95: {"nombre": "numero_registro_medico",             "longitud_max": 16,  "tipo": "alfanumerico"},
    
    # XIII. Amparos que reclama
    96: {"nombre": "total_facturado_quirurgicos",        "longitud_max": 15,  "tipo": "numerico"},
    97: {"nombre": "total_reclamado_quirurgicos",        "longitud_max": 15,  "tipo": "numerico"},
    98: {"nombre": "total_facturado_transporte",         "longitud_max": 15,  "tipo": "numerico"},
    99: {"nombre": "total_reclamado_transporte",         "longitud_max": 15,  "tipo": "numerico"},
    
    # XIV. Declaración
    100: {"nombre": "manifestacion_servicios_habilitados","longitud_max": 3,  "tipo": "numerico"},
    101: {"nombre": "descripcion_evento",                "longitud_max": 1000,"tipo": "alfanumerico"}
}

def get_nombre(idx: int) -> str:
    """Retorna el nombre del campo por índice."""
    return ESQUEMA.get(idx, {}).get("nombre", f"campo_desconocido_{idx}")

def get_longitud_max(idx: int) -> int:
    """Retorna la longitud máxima permitida para el campo."""
    return ESQUEMA.get(idx, {}).get("longitud_max", 50)

def extraer_año_egreso(fecha_egreso_str: str) -> str | None:
    """
    Extrae el año del campo fecha_egreso.
    Según el Anexo Técnico de ADRES, las fechas vienen en formato DD/MM/AAAA.
    Esta función es flexible y soporta si la clínica usa guiones o cambia el orden.
    """
    if not fecha_egreso_str or not str(fecha_egreso_str).strip():
        return None
    
    val = str(fecha_egreso_str).strip()
    
    # ADRES Estándar (Ej: 24/05/2024)
    if "/" in val:
        partes = val.split("/")
        if len(partes) == 3:
            # Si el último grupo tiene 4 dígitos, es el año (DD/MM/AAAA)
            if len(partes[2]) == 4: return partes[2]
            # Si el primer grupo tiene 4 dígitos, es el año (AAAA/MM/DD)
            if len(partes[0]) == 4: return partes[0]
            
    # Variación con guiones (Ej: 24-05-2024)
    if "-" in val:
        partes = val.split("-")
        if len(partes) == 3:
            if len(partes[2]) == 4: return partes[2]
            if len(partes[0]) == 4: return partes[0]

    # Caso en que venga pegado (Ej: 24052024 o 20240524)
    puro_numero = "".join(filter(str.isdigit, val))
    if len(puro_numero) == 8:
        # Si empieza con 20 (ej. 2024), ese es el año
        if puro_numero.startswith("20") or puro_numero.startswith("19"):
            return puro_numero[:4]
        # Sino, asumimos que los últimos 4 dígitos son el año
        return puro_numero[-4:]
        
    return None