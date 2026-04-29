"""
Validador Pre-Envío de Planos FURIPS — Circular 022 ADRES.

Revisa FURIPS1 + FURIPS2 + facturas PDF contra reglas estructurales,
de tipo de servicio, bloques quirúrgicos, economía y coherencia cruzada.

NO modifica los archivos — es solo lectura.
"""

from __future__ import annotations

import os
import re
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.parser import parsear_furips, get_campo
from schemas import furips1_schema as f1
from schemas import furips2_schema as f2

# ─── Imports para Fase 2 ────────────────────────────────────────
try:
    from database.db_connector import (
        obtener_datos_honorario, obtener_codigos_grupo,
        buscar_renombre, obtener_tarifa,
    )
    _DB_DISPONIBLE = True
except Exception:
    _DB_DISPONIBLE = False

# Patrones de tipo de servicio (desde glosa_tipo_servicio_processor)
_TYPE1_PATTERNS = [
    r"AMPOLLA", r"TABLETA", r"CAPSULA", r"JARABE", r"SUSPENSION",
    r"INYECTABLE", r"VIAL", r"HEPARINA", r"MEROPENEM", r"CEFTRIAXONA",
    r"DEXAMETASONA", r"CLINDAMICINA", r"VANCOMICINA", r"PARACETAMOL",
    r"TRAMADOL", r"ALCOHOL", r"ONDANSETRON", r"OMEPRAZOL", r"DIPIRONA",
    r"CEFAZOLINA", r"NAPROXENO", r"PREGABALINA", r"TAPENTADOL",
    r"LORAZEPAM", r"QUETIAPINA", r"NOREPINEFRINA", r"VASOPRESINA",
    r"MIDAZOLAM", r"FENTANYL", r"ACIDO TRANEXAMICO", r"SULBACTAM",
    r"RINGER", r"CLORURO DE SODIO", r"TOXOIDE TETANICO",
    r"DEXMEDETOMIDINA", r"POTASIO CLORURO", r"LIDOCAINA", r"RIFAMICINA",
    r"XENETIX",
]
_TYPE3_PATTERNS = [r"TRANSPORTE PRIMARIO", r"AMBULANCIA BASICA", r"TRASLADO PRIMARIO"]
_TYPE4_PATTERNS = [r"INTERINSTITUCION", r"TRANSPORTE SECUNDARIO", r"TRASLADO DE AMBULANCIA", r"AMBULANCIA MEDICALIZADA"]
_TYPE5_PATTERNS = [
    r"NUTRICION ENTERAL", r"NUTRICION PARENTERAL", r"FORMULA MAGISTRAL",
    r"FORMULA PEDIATRICA", r"BOLSA DE NUTRICION", r"SUPLEMENTO NUTRICIONAL",
    r"ALIMENTO PARA PROPOSITOS MEDICOS", r"PIVOT", r"NUTRICION",
]
_TYPE7_TRUE_PATTERNS = [
    r"OSTEOSINTESIS", r"HTA NANO", r"TORNILLO", r"PLACA",
    r"CLAVO", r"PIN", r"KIRSCHNER", r"FIBERWIRE", r"ANCLA",
    r"ARANDELA", r"TUTOR EXTERNO", r"ALAMBRE", r"CERCLAJE",
    r"FIJADOR", r"CANULAD", r"PROTESIS DE OSTEOSINTESIS",
    r"BASTONES? DE HOFFMAN",
]
_TYPE6_PATTERNS = [
    r"AQUACEL", r"APOSITO", r"VENDA", r"SONDA", r"CATETER",
    r"JERINGA", r"BRACE", r"MULETA", r"BASTON", r"CORSET",
    r"MEDIA HOMBRE", r"MEDIA CALCETIN", r"MUNEQUERA", r"ORTESIS",
    r"FERULA", r"DRENAJE", r"BOLSA DE COLOSTOMIA", r"STENT",
    r"FILTRO", r"MALLA", r"GASA", r"COMPRESA", r"ESPUMA",
    r"HIDROFIBRA", r"YELCO", r"MACROGOTEO", r"LLAVE DE TRES VIAS",
    r"CONECTOR CLAVE", r"CANULA", r"SONDA NASOGASTRICA", r"CYSTOFLO",
    r"CUELLO RIGIDO", r"FILADELFIA", r"AMBU", r"TUBO ENDOTRAQUEAL",
    r"SUJETADOR DE TUBO", r"SONDA DE SUCCION", r"PELICULA TRANSPARENTE",
    r"AGUJA HIPODERMICA", r"AGUJA ESPINAL", r"GUIA DE ENTUBACION",
    r"ZAPATO PARA YESO", r"PLEUROVAC", r"EQUIPO BOMBA",
    r"EXTENSION DE ANESTESIA", r"TUBO TRAMPA", r"INCENTIVO RESPIRATORIO",
    r"MATRIZ OSEA DESMINERALIZADA", r"TROCAR", r"BALON CIFOPLASTIA",
    r"CEMENTO VERTEBROPLASTIA", r"KIT DE HERRAMIENTAS", r"CABESTRILLO",
    r"CAMINADOR", r"SILLA DE RUEDAS", r"SISTEMA DE FIJAC",
    r"MENISCAL", r"SISTEMA DE GESTION DE FLUIDOS",
    r"SISTEMA DE GASTION DE FLUIDOS", r"SUPER SUTURA",
]
_TYPE2_PATTERNS = [
    r"CONSULTA", r"CURACION", r"RADIOGRAFIA", r"TOMOGRAFIA", r"RESONANCIA",
    r"ECOGRAFIA", r"TERAPIA", r"CIRUGIA", r"GLUCOMETRIA",
    r"ELECTROCARDIOGRAMA", r"PORTATILES", r"HABITACION",
    r"SALA ESPECIAL", r"SUERO ORINA Y OTROS", r"CUADRO HEMATICO",
    r"MEDICINA ESPECIAL", r"MEDICINA GENERAL", r"VALORACION",
    r"PROCEDIMIENTO", r"EXTRACCION", r"DESBRIDAMIENTO",
]
_TYPE8_PATTERNS = [r"NO INCLUIDO EN EL MANUAL TARIFARIO", r"NO INCLUIDO EN EL MANUAL", r"NO PBS", r"NO POS"]
# Códigos que son componentes, no padres quirúrgicos
COMPONENT_PARENT_CODES = {"39201", "39202", "39121", "39111", "39304", "39108"}

# ─── Mapeo Camas -> CUPS (Fase 3) ────────────────────────────────
MAPA_CAMAS_A_CUPS = {
    "38525": {"cups": "10A001", "desc": "INTERNACION COMPLEJIDAD ALTA HABITACION UNIPERSONAL (INCLUYE AISLAMIENTO)"},
    "38132": {"cups": "10A002", "desc": "INTERNACION COMPLEJIDAD ALTA HABITACION BIPERSONAL"},
    "38133": {"cups": "10A003", "desc": "INTERNACION COMPLEJIDAD ALTA TRES CAMAS"},
    "38134": {"cups": "10A004", "desc": "INTERNACION COMPLEJIDAD ALTA CUATRO O MAS CAMAS"},
}

# Keywords de conductor/pasajero para campo 102
KEYWORDS_CONDUCTOR = [
    "CALIDAD DE CONDUCTOR", "EN CALIDAD DE CONDUCTOR", "CONDUCTOR DE MOTO",
    "CONDUCTOR DE MOTOCICLETA", "CONDUCTORA DE MOTO",
    "CONDUCIENDO", "MANEJANDO", "PILOTO", "AL VOLANTE", "AL MANDO",
]
# Frases que indican que la victima NO es el conductor (es un tercero)
KEYWORDS_CONDUCTOR_TERCERO = [
    "CONDUCTOR SE DA A LA FUGA", "CONDUCTOR HUYE", "CONDUCTOR PIERDE EL CONTROL",
    "EL CONDUCTOR DE LA MISMA", "ARROLLADA POR CONDUCTOR",
    "ARROLLADO POR CONDUCTOR", "COLISIONADO POR CONDUCTOR",
    "CONDUCTOR DE MOTO EL CUAL SE DA A LA FUGA",
]
KEYWORDS_PASajero = [
    "OCUPANTE", "PASAJERO", "ACOMPANANTE", "COPILOTO",
    "PARRILLERO", "PASAJERA",
]
KEYWORDS_PEATON = [
    "PEATON", "PEATONA", "ATROPELLADO", "ARROLLADO",
    "ARROLLADA", "ATROPELLADA",
]

# ─── Catálogos Circular 022 ──────────────────────────────────────────

CATALOGO_RGO = {"0", "1", "6", ""}
CATALOGO_TIPO_DOC_VICTIMA = {"CC", "CE", "CN", "PA", "RC", "TI", "AS", "MS", "CD", "SC", "DE", "PE", "PT"}
CATALOGO_SEXO = {"F", "M", "O"}
CATALOGO_CONDICION_VICTIMA = {"1", "2", "3", "4"}
CATALOGO_NATURALEZA_EVENTO = {f"{i:02d}" for i in range(1, 18)} | {"25", "26", "27"}
CATALOGO_ZONA = {"U", "R", ""}
CATALOGO_ESTADO_ASEGURAMIENTO = {"1", "2", "3", "4", "6", "7", "8"}
CATALOGO_TIPO_VEHICULO = {"1", "2", "3", "4", "5", "6", "7", "8", "10", "14", "17", "19", "20", "21", "22"}
CATALOGO_TIPO_DOC_PROPIETARIO = {"CC", "CE", "PA", "RC", "TI", "AS", "MS", "CD", "SC", "DE", "PE", "PT", "NI"}
CATALOGO_TIPO_DOC_CONDUCTOR = {"CC", "CE", "PA", "RC", "TI", "AS", "MS", "CD", "SC", "DE", "PE", "PT"}
CATALOGO_TIPO_REFERENCIA = {"1", "2", "3"}
CATALOGO_TIPO_DOC_MEDICO = {"CC", "CE", "PE", "PA", "PT"}
CATALOGO_COBRO_AGOTAMIENTO = {"0", "1"}
CATALOGO_COMPLEJIDAD_QUIRURGICA = {"1", "2", "3"}
CATALOGO_SE_PRESTO_UCI = {"0", "1"}
CATALOGO_SERVICIOS_HABILITADOS = {"0", "1"}
CATALOGO_TIPO_SERVICIO_F2 = {"1", "2", "3", "4", "5", "6", "7", "8"}

# Patrones de fecha/hora Circular 022
RE_FECHA = re.compile(r"^(0[1-9]|[12][0-9]|3[01])/(0[1-9]|1[0-2])/\d{4}$")
RE_HORA = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
RE_NOMBRE_F1 = re.compile(r"^FURIPS1\d{12}\d{8}\.txt$")
RE_NOMBRE_F2 = re.compile(r"^FURIPS2\d{12}\d{8}\.txt$")

# Tipos de servicio donde el código debe ser vacío (Circular 022 §4)
TIPOS_SIN_CODIGO = {"3", "4", "5", "7", "8"}

# ─── Dataclasses ──────────────────────────────────────────────────────

@dataclass
class ValidationFinding:
    """Un hallazgo de validación."""
    rule_id: str
    category: str
    severity: str  # ERROR, WARN, INFO
    glosa_code: str
    factura: str = ""
    linea: Optional[int] = None
    campo: str = ""
    valor_actual: str = ""
    valor_esperado: str = ""
    mensaje: str = ""
    sugerencia: str = ""


@dataclass
class ValidationResult:
    """Resultado completo de validación."""
    job_id: str
    total_rules_executed: int = 0
    passed: int = 0
    warnings: int = 0
    errors: int = 0
    findings: List[Dict] = field(default_factory=list)
    resumen_por_factura: Dict[str, Dict] = field(default_factory=dict)
    duracion_segundos: float = 0.0
    duracion_humana: str = ""


# ─── Motor Principal ──────────────────────────────────────────────────

class PlanoValidator:
    """Validador determinístico de planos FURIPS (Fase 1+2: BD para bloques, patrones para tipos)."""

    def __init__(self, logger_cb: Optional[Callable] = None, desde_web: bool = False):
        self.logger_cb = logger_cb
        self.desde_web = desde_web
        self.findings: List[Dict] = []
        self._counts = {"passed": 0, "advertencias": 0, "errors": 0}
        self._ia_llamadas = 0

    def log(self, msg: str, nivel: str = "INFO"):
        if self.logger_cb:
            self.logger_cb(msg, nivel)

    def _add(self, rule_id: str, category: str, severity: str, glosa_code: str,
             factura: str = "", linea: Optional[int] = None, campo: str = "",
             valor_actual: str = "", valor_esperado: str = "",
             mensaje: str = "", sugerencia: str = ""):
        """Registra un hallazgo."""
        if severity == "ERROR":
            self._counts["errors"] += 1
        elif severity == "ADVERTENCIA":
            self._counts["advertencias"] += 1
        else:
            self._counts["passed"] += 1

        self.findings.append({
            "rule_id": rule_id,
            "category": category,
            "severity": severity,
            "glosa_code": glosa_code,
            "factura": factura,
            "linea": linea,
            "campo": campo,
            "valor_actual": valor_actual,
            "valor_esperado": valor_esperado,
            "mensaje": mensaje,
            "sugerencia": sugerencia,
        })

    # ─── Helpers ────────────────────────────────────────────────────
    def _safe_int(self, value: Any) -> int:
        try:
            return int(float(str(value or "0").strip()))
        except Exception:
            return 0

    def _format_duracion(self, segundos: float) -> str:
        total = max(0, int(round(segundos)))
        horas, resto = divmod(total, 3600)
        minutos, segs = divmod(resto, 60)
        partes = []
        if horas:
            partes.append(f"{horas}h")
        if minutos:
            partes.append(f"{minutos}min")
        if segs or not partes:
            partes.append(f"{segs}seg")
        return " ".join(partes)

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA A: Nombre de Archivo
    # ═══════════════════════════════════════════════════════════════

    def _validar_nombres_archivo(self, ruta_f1: str, ruta_f2: str):
        if getattr(self, 'desde_web', False):
            return  # Nombres renombrados por el upload, no validar
        nombre_f1 = os.path.basename(ruta_f1)
        nombre_f2 = os.path.basename(ruta_f2)

        if not RE_NOMBRE_F1.match(nombre_f1):
            self._add("A01", "NOMBRE_ARCHIVO", "ERROR", "022",
                      mensaje=f"FURIPS1: nombre '{nombre_f1}' no cumple formato FURIPS1+12dig+8dig.txt",
                      sugerencia="Renombra el archivo: FURIPS1[cod_hab12][fechaDDMMAAAA].txt")

        if not RE_NOMBRE_F2.match(nombre_f2):
            self._add("A02", "NOMBRE_ARCHIVO", "ERROR", "022",
                      mensaje=f"FURIPS2: nombre '{nombre_f2}' no cumple formato FURIPS2+12dig+8dig.txt",
                      sugerencia="Renombra el archivo: FURIPS2[cod_hab12][fechaDDMMAAAA].txt")

        # Extraer código habilitación de ambos nombres
        match_f1 = re.search(r"FURIPS1(\d{12})", nombre_f1)
        match_f2 = re.search(r"FURIPS2(\d{12})", nombre_f2)
        if match_f1 and match_f2:
            cod_f1 = match_f1.group(1)
            cod_f2 = match_f2.group(1)
            if cod_f1 != cod_f2:
                self._add("A03", "NOMBRE_ARCHIVO", "ERROR", "022",
                          mensaje=f"Código habilitación no coincide: F1={cod_f1}, F2={cod_f2}",
                          sugerencia="Ambos archivos deben tener el mismo código de habilitación.")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA B: Estructura FURIPS1
    # ═══════════════════════════════════════════════════════════════

    def _validar_estructura_f1(self, filas_f1: List[List[str]]):
        for num_fila, fila in enumerate(filas_f1, start=1):
            factura = get_campo(fila, f1.IDX_FACTURA)

            # B01: 102 columnas exactas (ya garantizado por parser, pero verificamos)
            if len(fila) != 102:
                self._add("B01", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila,
                          mensaje=f"La línea tiene {len(fila)} columnas, debe tener 102.")

            # B02: RGO
            rgo = get_campo(fila, 1)
            if rgo not in CATALOGO_RGO:
                self._add("B02", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="RGO",
                          valor_actual=rgo,
                          mensaje=f"RGO '{rgo}' no permitido.",
                          sugerencia="Valores permitidos: 0, 1, 6 o vacío.")

            # B03: Tipo Doc Víctima
            tipo_doc = get_campo(fila, 9)
            if tipo_doc not in CATALOGO_TIPO_DOC_VICTIMA:
                self._add("B03", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Tipo Doc Víctima",
                          valor_actual=tipo_doc,
                          mensaje=f"Tipo documento '{tipo_doc}' no válido.",
                          sugerencia="Catálogo: CC, CE, CN, PA, RC, TI, AS, MS, CD, SC, DE, PE, PT.")

            # B04: Sexo
            sexo = get_campo(fila, 13)
            if sexo not in CATALOGO_SEXO:
                self._add("B04", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Sexo",
                          valor_actual=sexo,
                          mensaje=f"Sexo '{sexo}' no válido.",
                          sugerencia="Valores permitidos: F, M, O.")

            # B05: Naturaleza Evento
            nat = get_campo(fila, 19)
            if nat and nat not in CATALOGO_NATURALEZA_EVENTO:
                self._add("B05", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Naturaleza Evento",
                          valor_actual=nat,
                          mensaje=f"Naturaleza evento '{nat}' no válida.",
                          sugerencia="Catálogo 01-17, 25-27.")

            # B06: Estado Aseguramiento
            est_aseg = get_campo(fila, 27)
            if est_aseg and est_aseg not in CATALOGO_ESTADO_ASEGURAMIENTO:
                self._add("B06", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Estado Aseguramiento",
                          valor_actual=est_aseg,
                          mensaje=f"Estado aseguramiento '{est_aseg}' no válido.",
                          sugerencia="Catálogo: 1, 2, 3, 4, 6, 7, 8.")

            # B07: Tipo Vehículo
            tipo_veh = get_campo(fila, 30)
            if tipo_veh and tipo_veh not in CATALOGO_TIPO_VEHICULO:
                self._add("B07", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Tipo Vehículo",
                          valor_actual=tipo_veh,
                          mensaje=f"Tipo vehículo '{tipo_veh}' no válido.",
                          sugerencia="Catálogo: 1-8, 10, 14, 17, 19-22.")

            # B08: Complejidad Quirúrgica
            comp_quir = get_campo(fila, 38)
            if comp_quir and comp_quir not in CATALOGO_COMPLEJIDAD_QUIRURGICA:
                self._add("B08", "ESTRUCTURA_F1", "ADVERTENCIA", "2108",
                          factura=factura, linea=num_fila, campo="Complejidad Quirúrgica",
                          valor_actual=comp_quir,
                          mensaje=f"Complejidad '{comp_quir}' no está en catálogo 1,2,3.")

            # B09: Servicios Habilitados
            serv_hab = get_campo(fila, 100)
            if serv_hab not in CATALOGO_SERVICIOS_HABILITADOS:
                self._add("B09", "ESTRUCTURA_F1", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Servicios Habilitados",
                          valor_actual=serv_hab,
                          mensaje=f"Campo 101 debe ser 0 o 1, es '{serv_hab}'.")

            # B10: Vehículo asegurado → obligatorios placa, aseguradora, póliza, fechas
            if est_aseg in {"1", "4", "6"}:
                for idx, nombre in [(29, "Placa"), (31, "Cód. Aseguradora"),
                                     (32, "Póliza"), (33, "F. Inicio Póliza"),
                                     (34, "F. Fin Póliza")]:
                    val = get_campo(fila, idx)
                    if not val:
                        self._add("B10", "ESTRUCTURA_F1", "ERROR", "022",
                                  factura=factura, linea=num_fila, campo=nombre,
                                  mensaje=f"{nombre} es obligatorio cuando Estado Aseguramiento={est_aseg}.")

            # B11: Vehículo fantasma → vacíos propietario y conductor
            if est_aseg == "3":
                for idx in range(43, 63):
                    val = get_campo(fila, idx)
                    if val:
                        nombre = f1.get_nombre(idx)
                        self._add("B11", "ESTRUCTURA_F1", "ERROR", "022",
                                  factura=factura, linea=num_fila, campo=nombre,
                                  mensaje=f"{nombre} debe estar vacío (vehículo fantasma).")

            # B12: Accidente de tránsito → SIRAS + Condición Víctima
            if nat == "01":
                siras = get_campo(fila, 35)
                cond_vic = get_campo(fila, 18)
                if not siras:
                    self._add("B12", "ESTRUCTURA_F1", "ERROR", "022",
                              factura=factura, linea=num_fila, campo="Radicado SIRAS",
                              mensaje="Radicado SIRAS obligatorio para accidente de tránsito.")
                if cond_vic not in CATALOGO_CONDICION_VICTIMA:
                    self._add("B12", "ESTRUCTURA_F1", "ERROR", "022",
                              factura=factura, linea=num_fila, campo="Condición Víctima",
                              valor_actual=cond_vic,
                              mensaje="Condición víctima obligatoria (1-4) para accidente de tránsito.")

            # B13: UCI → días > 0
            uci = get_campo(fila, 41)
            if uci == "1":
                dias_uci = self._safe_int(get_campo(fila, 42))
                if dias_uci <= 0:
                    self._add("B13", "ESTRUCTURA_F1", "ERROR", "022",
                              factura=factura, linea=num_fila, campo="Días UCI",
                              valor_actual=str(dias_uci),
                              mensaje="Si se prestó UCI, días UCI debe ser > 0.")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA C: Estructura FURIPS2
    # ═══════════════════════════════════════════════════════════════

    def _validar_estructura_f2(self, filas_f2: List[List[str]], facturas_f1: set):
        for num_fila, fila in enumerate(filas_f2, start=1):
            factura = get_campo(fila, f2.IDX_FACTURA)
            tipo_srv = get_campo(fila, f2.IDX_TIPO)
            codigo = get_campo(fila, f2.IDX_CODIGO)
            consecutivo = get_campo(fila, f2.IDX_CONSECUTIVO)
            cantidad = self._safe_int(get_campo(fila, f2.IDX_CANTIDAD))
            vlr_unit = self._safe_int(get_campo(fila, f2.IDX_VLR_UNIT))
            vlr_total = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            vlr_reclam = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM))

            # C01: 9 columnas
            if len(fila) != 9:
                self._add("C01", "ESTRUCTURA_F2", "ERROR", "022",
                          factura=factura, linea=num_fila,
                          mensaje=f"La línea tiene {len(fila)} columnas, debe tener 9.")

            # C02: Tipo Servicio válido
            if tipo_srv not in CATALOGO_TIPO_SERVICIO_F2:
                self._add("C02", "ESTRUCTURA_F2", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Tipo Servicio",
                          valor_actual=tipo_srv,
                          mensaje=f"Tipo servicio '{tipo_srv}' no válido.",
                          sugerencia="Catálogo: 1-8.")

            # C03: Código vacío para tipos 3,4,5,7,8
            if tipo_srv in TIPOS_SIN_CODIGO and codigo:
                self._add("C03", "ESTRUCTURA_F2", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="Código Servicio",
                          valor_actual=codigo,
                          mensaje=f"Tipo {tipo_srv} debe tener código vacío.",
                          sugerencia="Los tipos 3,4,5,7,8 no llevan código.")

            # C04: Consecutivo debe coincidir con F1[3]
            if factura in facturas_f1:
                # Validado en _validar_coherencia_f1_f2
                pass

            # C05: CANT × VU ≈ VT
            if tipo_srv == "2":
                # Excepción bloque quirúrgico: línea padre puede tener todo en cero
                if cantidad == 0 and vlr_unit == 0 and vlr_total == 0 and vlr_reclam == 0:
                    continue
            expected_vt = cantidad * vlr_unit
            if abs(vlr_total - expected_vt) > 1:  # tolerancia de 1 por redondeo
                self._add("C05", "ESTRUCTURA_F2", "ERROR", "2108",
                          factura=factura, linea=num_fila, campo="VLR_TOTAL",
                          valor_actual=str(vlr_total),
                          valor_esperado=str(expected_vt),
                          mensaje=f"CANT({cantidad}) × VU({vlr_unit}) = {expected_vt} ≠ VTF({vlr_total}).")

            # C06: VLR_RECLAM ≤ VLR_TOTAL
            if vlr_reclam > vlr_total:
                self._add("C06", "ESTRUCTURA_F2", "ERROR", "022",
                          factura=factura, linea=num_fila, campo="VLR_RECLAM",
                          valor_actual=str(vlr_reclam),
                          valor_esperado=f"≤ {vlr_total}",
                          mensaje=f"VLR_RECLAM({vlr_reclam}) > VLR_TOTAL({vlr_total}).")

            # C07: Sin decimales en valores
            for idx, nombre in [(5, "Cantidad"), (6, "V. Unitario"),
                                 (7, "V. Facturado"), (8, "V. Reclamado")]:
                raw = get_campo(fila, idx)
                if "." in raw or "," in raw:
                    self._add("C07", "ESTRUCTURA_F2", "ERROR", "022",
                              factura=factura, linea=num_fila, campo=nombre,
                              valor_actual=raw,
                              mensaje=f"'{nombre}' contiene decimales '{raw}'.",
                              sugerencia="Los valores deben ser enteros, sin separadores.")

            # C08: Longitudes máximas
            for idx, nombre, max_len in [(0, "Factura", 20), (1, "Consecutivo", 20),
                                          (3, "Código", 15), (4, "Descripción", 100)]:
                val = get_campo(fila, idx)
                if len(val) > max_len:
                    self._add("C08", "ESTRUCTURA_F2", "ERROR", "022",
                              factura=factura, linea=num_fila, campo=nombre,
                              valor_actual=f"{len(val)} chars",
                              mensaje=f"'{nombre}' excede {max_len} caracteres (tiene {len(val)}).")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA F: Coherencia Cruzada F1 <-> F2
    # ═══════════════════════════════════════════════════════════════

    def _validar_coherencia_f1_f2(self, filas_f1: List[List[str]], filas_f2: List[List[str]]):
        # Construir conjuntos de facturas
        facturas_f1 = {}
        for fila in filas_f1:
            factura = get_campo(fila, f1.IDX_FACTURA)
            if factura:
                facturas_f1[factura] = fila

        facturas_f2 = set()
        sum_vt_no_transporte = 0
        sum_vr_no_transporte = 0
        sum_vt_transporte = 0
        sum_vr_transporte = 0

        for fila in filas_f2:
            factura = get_campo(fila, f2.IDX_FACTURA)
            if factura:
                facturas_f2.add(factura)
            tipo = get_campo(fila, f2.IDX_TIPO)
            vtf = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            vtr = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM))

            if tipo == "3":
                sum_vt_transporte += vtf
                sum_vr_transporte += vtr
            else:
                sum_vt_no_transporte += vtf
                sum_vr_no_transporte += vtr

        # F01: F1[96] = SUM(F2[7]) excluyendo tipo 3
        for factura, fila_f1 in facturas_f1.items():
            f1_total_fac_med = self._safe_int(get_campo(fila_f1, 96))
            f1_total_rec_med = self._safe_int(get_campo(fila_f1, 97))
            f1_total_fac_trans = self._safe_int(get_campo(fila_f1, 98))
            f1_total_rec_trans = self._safe_int(get_campo(fila_f1, 99))

            # Acumular por factura desde F2
            fac_vt_no_trans = 0
            fac_vr_no_trans = 0
            fac_vt_trans = 0
            fac_vr_trans = 0

            for fila_f2 in filas_f2:
                if get_campo(fila_f2, f2.IDX_FACTURA) != factura:
                    continue
                tipo = get_campo(fila_f2, f2.IDX_TIPO)
                vtf = self._safe_int(get_campo(fila_f2, f2.IDX_VLR_TOTAL))
                vtr = self._safe_int(get_campo(fila_f2, f2.IDX_VLR_RECLAM))
                if tipo == "3":
                    fac_vt_trans += vtf
                    fac_vr_trans += vtr
                else:
                    fac_vt_no_trans += vtf
                    fac_vr_no_trans += vtr

            # Comparar por factura contra F1
            if fac_vt_no_trans > 0 and abs(f1_total_fac_med - fac_vt_no_trans) > 1:
                self._add("F01", "COHERENCIA", "ERROR", "022",
                          factura=factura,
                          valor_actual=str(f1_total_fac_med),
                          valor_esperado=str(fac_vt_no_trans),
                          mensaje=f"F1[97]={f1_total_fac_med} vs SUM(F2.VTF no-tipo3)={fac_vt_no_trans} "
                                  f"(diff={f1_total_fac_med - fac_vt_no_trans}).")

            if fac_vr_no_trans > 0 and abs(f1_total_rec_med - fac_vr_no_trans) > 1:
                self._add("F02", "COHERENCIA", "ERROR", "022",
                          factura=factura,
                          valor_actual=str(f1_total_rec_med),
                          valor_esperado=str(fac_vr_no_trans),
                          mensaje=f"F1[98]={f1_total_rec_med} vs SUM(F2.VTR no-tipo3)={fac_vr_no_trans}.")

            if fac_vt_trans > 0 and abs(f1_total_fac_trans - fac_vt_trans) > 1:
                self._add("F03", "COHERENCIA", "ERROR", "022",
                          factura=factura,
                          valor_actual=str(f1_total_fac_trans),
                          valor_esperado=str(fac_vt_trans),
                          mensaje=f"F1[99]={f1_total_fac_trans} vs SUM(F2.VTF tipo3)={fac_vt_trans}.")

            if fac_vr_trans > 0 and abs(f1_total_rec_trans - fac_vr_trans) > 1:
                self._add("F04", "COHERENCIA", "ERROR", "022",
                          factura=factura,
                          valor_actual=str(f1_total_rec_trans),
                          valor_esperado=str(fac_vr_trans),
                          mensaje=f"F1[100]={f1_total_rec_trans} vs SUM(F2.VTR tipo3)={fac_vr_trans}.")

        # F05: Cada factura en F2 existe en F1
        for factura_f2 in facturas_f2:
            if factura_f2 and factura_f2 not in facturas_f1:
                self._add("F05", "COHERENCIA", "ERROR", "2103",
                          factura=factura_f2,
                          mensaje=f"Factura '{factura_f2}' existe en FURIPS2 pero NO en FURIPS1.")

        # F06: Cada factura en F1 existe en F2 (advertencia)
        for factura_f1 in facturas_f1:
            if factura_f1 and factura_f1 not in facturas_f2:
                self._add("F06", "COHERENCIA", "ADVERTENCIA", "2103",
                          factura=factura_f1,
                          mensaje=f"Factura '{factura_f1}' existe en FURIPS1 pero NO en FURIPS2.")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA H: Fechas y Formatos
    # ═══════════════════════════════════════════════════════════════

    def _validar_fechas_f1(self, filas_f1: List[List[str]]):
        campos_fecha = [
            (11, "Fecha Nacimiento"), (12, "Fecha Fallecimiento"),
            (22, "Fecha Ocurrencia"), (33, "F. Inicio Póliza"),
            (34, "F. Fin Póliza"), (64, "Fecha Remisión"),
            (69, "Fecha Aceptación"), (79, "Fecha Ingreso"),
            (81, "Fecha Egreso"),
        ]
        campos_hora = [
            (23, "Hora Ocurrencia"), (65, "Hora Salida"),
            (70, "Hora Aceptación"), (80, "Hora Ingreso"),
            (82, "Hora Egreso"),
        ]

        for num_fila, fila in enumerate(filas_f1, start=1):
            factura = get_campo(fila, f1.IDX_FACTURA)

            # H01: Fechas DD/MM/AAAA
            for idx, nombre in campos_fecha:
                val = get_campo(fila, idx)
                if val and not RE_FECHA.match(val):
                    self._add("H01", "FECHAS", "ERROR", "2103",
                              factura=factura, linea=num_fila, campo=nombre,
                              valor_actual=val,
                              mensaje=f"Formato de fecha inválido: '{val}'. Debe ser DD/MM/AAAA.")

            # H02: Horas HH:MM
            for idx, nombre in campos_hora:
                val = get_campo(fila, idx)
                if val and not RE_HORA.match(val):
                    self._add("H02", "FECHAS", "ERROR", "2103",
                              factura=factura, linea=num_fila, campo=nombre,
                              valor_actual=val,
                              mensaje=f"Formato de hora inválido: '{val}'. Debe ser HH:MM (24h).")

            # H03: Egreso ≥ Ingreso
            fecha_ing = get_campo(fila, 79)
            fecha_egr = get_campo(fila, 81)
            if fecha_ing and fecha_egr and RE_FECHA.match(fecha_ing) and RE_FECHA.match(fecha_egr):
                try:
                    parts_ing = fecha_ing.split("/")
                    parts_egr = fecha_egr.split("/")
                    ing = (int(parts_ing[2]), int(parts_ing[1]), int(parts_ing[0]))
                    egr = (int(parts_egr[2]), int(parts_egr[1]), int(parts_egr[0]))
                    if egr < ing:
                        self._add("H03", "FECHAS", "ERROR", "2103",
                                  factura=factura, linea=num_fila,
                                  campo="Fecha Egreso vs Ingreso",
                                  valor_actual=f"{fecha_egr} < {fecha_ing}",
                                  mensaje="Fecha de egreso es anterior a la fecha de ingreso.")
                except Exception:
                    pass

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA D: Bloques Quirúrgicos (Glosa 2108 preventiva)
    # ═══════════════════════════════════════════════════════════════

    def _validar_bloques_quirurgicos(self, filas_f2: List[List[str]]):
        """Valida estructura de bloques quirurgicos: padre SOAT, honorarios, grupo."""
        # Agrupar lineas por factura
        por_factura: Dict[str, List[tuple]] = {}
        for num_fila, fila in enumerate(filas_f2, start=1):
            factura = get_campo(fila, f2.IDX_FACTURA)
            tipo = get_campo(fila, f2.IDX_TIPO)
            if tipo == "2" and factura:
                por_factura.setdefault(factura, []).append((num_fila, fila))

        for factura, lineas in por_factura.items():
            padres = []
            hijos = []
            for num_fila, fila in lineas:
                codigo = get_campo(fila, f2.IDX_CODIGO)
                descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper()
                cantidad = self._safe_int(get_campo(fila, f2.IDX_CANTIDAD))
                vlr_total = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
                vlr_reclam = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM))

                # D01: Detectar linea padre (tipo=2, cant=0, valores=0)
                es_padre = (cantidad == 0 and vlr_total == 0 and vlr_reclam == 0)

                if es_padre:
                    padres.append((num_fila, fila, codigo, descripcion))
                else:
                    hijos.append((num_fila, fila, codigo, descripcion))

            # D03: Verificar que el padre no sea 39XXX
            for num_fila, fila, codigo, descripcion in padres:
                if re.fullmatch(r"39\d{3}", codigo):
                    self._add("D03", "BLOQUE_QUIRURGICO", "ERROR", "2108",
                              factura=factura, linea=num_fila, campo="Codigo Padre",
                              valor_actual=codigo,
                              mensaje=f"El codigo {codigo} parece un honorario (39XXX), no un padre SOAT.",
                              sugerencia="El codigo padre SOAT nunca empieza por 39.")

                # D07: Verificar en BD que el codigo sea un SOAT valido
                if _DB_DISPONIBLE and codigo:
                    try:
                        datos = obtener_datos_honorario(codigo)
                        if not datos:
                            self._add("D07", "BLOQUE_QUIRURGICO", "ADVERTENCIA", "2108",
                                      factura=factura, linea=num_fila, campo="Codigo Padre",
                                      valor_actual=codigo,
                                      mensaje=f"Codigo {codigo} no encontrado en la BD de honorarios.",
                                      sugerencia="Verifica que sea un codigo SOAT valido.")
                    except Exception:
                        pass

            # D02: Padres sin HONORARIOS CIRUJANO
            if padres:
                for num_fila_p, fila_p, cod_p, desc_p in padres:
                    tiene_cirujano = False
                    for num_fila_h, fila_h, cod_h, desc_h in hijos:
                        if "HONORARIOS CIRUJANO" in desc_h and cod_p in desc_h:
                            tiene_cirujano = True
                            # D04: Verificar que honorario sea 39XXX
                            if not re.fullmatch(r"39\d{3}", cod_h):
                                self._add("D04", "BLOQUE_QUIRURGICO", "ADVERTENCIA", "2108",
                                          factura=factura, linea=num_fila_h, campo="Honorario",
                                          valor_actual=cod_h,
                                          mensaje=f"Honorario cirujano {cod_h} no es formato 39XXX.",
                                          sugerencia="Los honorarios de cirujano deben empezar por 39.")
                            break
                    if not tiene_cirujano:
                        self._add("D02", "BLOQUE_QUIRURGICO", "ERROR", "2108",
                                  factura=factura, linea=num_fila_p, campo="HONORARIOS CIRUJANO",
                                  valor_actual=cod_p,
                                  mensaje=f"El padre SOAT {cod_p} no tiene linea HONORARIOS CIRUJANO.",
                                  sugerencia="Agrega una linea con codigo 39XXX y descripcion '{codigo} HONORARIOS CIRUJANO'.")

            # D05+D06: Validar grupo quirurgico si BD disponible
            if _DB_DISPONIBLE and padres and hijos:
                for num_fila_p, fila_p, cod_p, desc_p in padres:
                    try:
                        datos = obtener_datos_honorario(cod_p)
                        if datos:
                            grupo = str(datos.get("grupo_quirurgico") or "").strip()
                            if grupo:
                                codigos_grupo = obtener_codigos_grupo(grupo)
                                # Verificar que los hijos pertenezcan al grupo
                                for num_fila_h, fila_h, cod_h, desc_h in hijos:
                                    if cod_h in codigos_grupo:
                                        continue  # OK
                                    # Verificar si es renombre
                                    renombre = buscar_renombre(cod_h)
                                    if renombre and renombre.get("tipo") in {"esp", "ane", "ayu", "sal", "mat"}:
                                        continue  # OK, es un componente valido
                                    # Si no esta en grupo ni es renombre, podria ser huerfano
                                    if "HONORARIOS" in desc_h or "DERECHOS DE SALA" in desc_h or "MATERIALES" in desc_h:
                                        self._add("D06", "BLOQUE_QUIRURGICO", "ADVERTENCIA", "2108",
                                                  factura=factura, linea=num_fila_h, campo="Componente",
                                                  valor_actual=cod_h,
                                                  mensaje=f"Componente {cod_h} no pertenece al grupo {grupo} del padre {cod_p}.",
                                                  sugerencia="Verifica que el codigo corresponda al grupo quirurgico correcto.")
                    except Exception:
                        pass

            # Sin padres pero con procedimientos tipo 2: solo marcar si es SOAT conocido
            if not padres and hijos:
                for num_fila_h, fila_h, cod_h, desc_h in hijos:
                    if re.fullmatch(r"39\d{3}", cod_h):
                        continue  # es honorario, no padre
                    # Solo marcar si esta en BD de honorarios (es un SOAT real)
                    es_soat = False
                    if _DB_DISPONIBLE:
                        try:
                            datos = obtener_datos_honorario(cod_h)
                            if datos:
                                es_soat = True
                        except Exception:
                            pass
                    if es_soat:
                        self._add("D01", "BLOQUE_QUIRURGICO", "ERROR", "2108",
                                  factura=factura, linea=num_fila_h, campo="Padre SOAT",
                                  valor_actual=cod_h,
                                  mensaje=f"Procedimiento SOAT {cod_h} sin linea padre (cant=0, valores=0).",
                                  sugerencia=f"Agrega una linea con tipo=2, codigo={cod_h}, cant=0, vtf=0, vtr=0.")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA E: Tipo de Servicio (Glosa 2110/2108 no-proc)
    # ═══════════════════════════════════════════════════════════════

    def _inferir_tipo_esperado(self, descripcion: str, codigo: str) -> Optional[str]:
        """Infiera el tipo de servicio correcto basado en patrones de descripcion."""
        desc = descripcion.upper()
        # Transporte y nutricion primero (son muy especificos)
        if self._has_any(desc, _TYPE4_PATTERNS):
            return "4"
        if self._has_any(desc, _TYPE3_PATTERNS):
            return "3"
        if self._has_any(desc, _TYPE5_PATTERNS):
            return "5"
        # Osteosintesis antes que dispositivos (tornillos, placas, clavos)
        if self._has_any(desc, _TYPE7_TRUE_PATTERNS):
            return "7"
        # CONSULTA y procedimientos antes que medicamentos
        # "CONSULTA AMBULATORIA DE MEDICINA" NO es medicamento, es tipo 2
        if self._has_any(desc, _TYPE2_PATTERNS):
            return "2"
        if self._has_any(desc, _TYPE6_PATTERNS):
            return "6"
        if self._has_any(desc, _TYPE1_PATTERNS):
            return "1"
        if self._has_any(desc, _TYPE8_PATTERNS):
            return "8"
        # Si el codigo empieza por 39, probablemente es tipo 2 (procedimiento)
        if re.fullmatch(r"39\d{3}", codigo):
            return "2"
        return None

    def _has_any(self, text: str, patterns: List[str]) -> bool:
        return any(re.search(pattern, text) for pattern in patterns)

    def _validar_tipos_servicio(self, filas_f2: List[List[str]]):
        """Valida que el tipo de servicio corresponda a la descripcion/codigo."""
        for num_fila, fila in enumerate(filas_f2, start=1):
            factura = get_campo(fila, f2.IDX_FACTURA)
            tipo_actual = get_campo(fila, f2.IDX_TIPO)
            codigo = get_campo(fila, f2.IDX_CODIGO)
            descripcion = get_campo(fila, f2.IDX_DESCRIPCION)

            if not tipo_actual:
                continue

            tipo_esperado = self._inferir_tipo_esperado(descripcion, codigo)
            if tipo_esperado and tipo_esperado != tipo_actual:
                confianza = "alta"
                # Determinar severidad segun que tan claro es el patron
                if tipo_actual == "2" and tipo_esperado in {"1", "6", "7"}:
                    severidad = "ERROR"  # Medicamento/dispositivo/osteosintesis como procedimiento es grave
                elif tipo_actual == "1" and tipo_esperado == "7":
                    severidad = "ERROR"  # Osteosintesis como medicamento es grave
                elif tipo_actual == "6" and tipo_esperado == "7":
                    severidad = "ERROR"  # Osteosintesis como dispositivo es grave
                elif tipo_esperado in {"3", "4", "5"} and tipo_actual not in {"3", "4", "5"}:
                    severidad = "ERROR"  # Transporte/nutricion mal clasificado
                else:
                    severidad = "ADVERTENCIA"

                nombres_tipo = {"1": "Medicamentos", "2": "Procedimientos", "3": "Transporte Primario",
                                "4": "Transporte Secundario", "5": "Insumos", "6": "Dispositivos Medicos",
                                "7": "Material de Osteosintesis", "8": "No incluido en Manual"}
                self._add("E01", "TIPO_SERVICIO", severidad, "2110",
                          factura=factura, linea=num_fila, campo="Tipo Servicio",
                          valor_actual=f"{tipo_actual} ({nombres_tipo.get(tipo_actual, '?')})",
                          valor_esperado=f"{tipo_esperado} ({nombres_tipo.get(tipo_esperado, '?')})",
                          mensaje=f"Tipo servicio {tipo_actual} parece incorrecto. "
                                  f"Por descripcion deberia ser tipo {tipo_esperado}.",
                          sugerencia=f"Cambia el tipo de {tipo_actual} a {tipo_esperado}.")

            # E08: Sin certeza pero patrones sugieren duda
            elif not tipo_esperado and codigo:
                # Verificar codigos que normalmente son procedimientos pero tienen tipo raro
                if re.fullmatch(r"\d{5}", codigo) and not re.fullmatch(r"39\d{3}", codigo):
                    if tipo_actual in {"1", "6", "7"}:
                        self._add("E08", "TIPO_SERVICIO", "ADVERTENCIA", "2110",
                                  factura=factura, linea=num_fila, campo="Tipo Servicio",
                                  valor_actual=tipo_actual,
                                  mensaje=f"Codigo {codigo} parece un procedimiento (5 digitos) pero tipo={tipo_actual}.",
                                  sugerencia="Verifica que el tipo de servicio sea correcto para este codigo.")

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA G: Reglas Especiales (IA campo 102, CUPS, Camas)
    # ═══════════════════════════════════════════════════════════════

    def _analizar_campo_102(self, texto: str) -> Dict[str, Any]:
        """Analiza el campo 102 (descripcion del evento) con IA o keywords."""
        resultado = {
            "es_conductor": False,
            "es_ocupante": False,
            "es_peaton": False,
            "menciona_vehiculo": False,
            "placa_detectada": "",
            "confianza": "deterministica",
        }
        if not texto:
            return resultado

        texto_upper = texto.upper()

        # Deteccion por keywords
        # Primero verificar si "conductor" se refiere a un tercero
        conductor_tercero = any(kw in texto_upper for kw in KEYWORDS_CONDUCTOR_TERCERO)
        resultado["es_conductor"] = any(kw in texto_upper for kw in KEYWORDS_CONDUCTOR) and not conductor_tercero
        resultado["es_ocupante"] = any(kw in texto_upper for kw in KEYWORDS_PASajero)
        resultado["es_peaton"] = any(kw in texto_upper for kw in KEYWORDS_PEATON)
        # Si es peaton y el conductor es tercero, la victima es peaton, no conductor
        if resultado["es_peaton"] and conductor_tercero:
            resultado["es_conductor"] = False

        # Detectar placa en el texto (formato colombiano: 3 letras + 3 digitos)
        match_placa = re.search(r"\b([A-Z]{3}\d{2,3}[A-Z]?)\b", texto_upper)
        if match_placa:
            resultado["placa_detectada"] = match_placa.group(1)
            resultado["menciona_vehiculo"] = True

        if any(kw in texto_upper for kw in ["MOTO", "VEHICULO", "CARRO", "PLACA", "AUTOMOVIL", "CAMIONETA", "BUS"]):
            resultado["menciona_vehiculo"] = True

        # IA solo para casos ambiguos (max 20 llamadas por validacion)
        if not hasattr(self, '_ia_llamadas'):
            self._ia_llamadas = 0
        ambiguo = (
            (resultado['es_conductor'] and resultado['es_peaton']) or
            (resultado['es_ocupante'] and resultado['es_conductor']) or
            (not resultado['es_conductor'] and not resultado['es_peaton'] and not resultado['es_ocupante']
             and resultado['menciona_vehiculo'])
        )
        if ambiguo and self._ia_llamadas < 20:
            try:
                from services.ai_extractor import _get_client
                import config as cfg
                if cfg.OPENAI_API_KEY:
                    self._ia_llamadas += 1
                    cliente = _get_client()
                    prompt = (
                        "Analiza este texto de descripcion de evento FURIPS y determina el rol "
                        "de la victima en el accidente de transito. Responde SOLO con JSON:\n"
                        '{"rol": "conductor|ocupante|peaton|otro", "menciona_placa": true|false, '
                        '"placa": "XXX000" o null, "hay_vehiculo": true|false, '
                        '"confianza": "alta|media|baja"}\n\n'
                        f"TEXTO: {texto[:800]}"
                    )
                    response = cliente.chat.completions.create(
                        model=cfg.OPENAI_MODEL,
                        messages=[{"role": "user", "content": prompt}],
                        response_format={"type": "json_object"},
                        temperature=0.0,
                        max_completion_tokens=150,
                    )
                    import json
                    ia_result = json.loads(response.choices[0].message.content)
                    rol_ia = str(ia_result.get("rol") or "").lower()
                    resultado["es_conductor"] = resultado["es_conductor"] or (rol_ia == "conductor")
                    resultado["es_ocupante"] = resultado["es_ocupante"] or (rol_ia == "ocupante")
                    resultado["es_peaton"] = resultado["es_peaton"] or (rol_ia == "peaton")
                    if ia_result.get("placa"):
                        resultado["placa_detectada"] = str(ia_result.get("placa") or "")
                    resultado["menciona_vehiculo"] = resultado["menciona_vehiculo"] or bool(ia_result.get("hay_vehiculo"))
                    resultado["confianza"] = str(ia_result.get("confianza", "media"))
            except Exception:
                pass  # IA no disponible, usar solo keywords

        return resultado

    def _validar_reglas_especiales(self, filas_f1: List[List[str]], filas_f2: List[List[str]]):
        """Ejecuta validaciones especiales: IA campo 102, CUPS, camas->CUPS."""

        # Construir indice de facturas F1 para busqueda rapida
        f1_por_factura = {}
        for num_fila, fila in enumerate(filas_f1, start=1):
            factura = get_campo(fila, f1.IDX_FACTURA)
            if factura:
                f1_por_factura[factura] = (num_fila, fila)

        # ─── G01/G02: IA en campo 102 ────────────────────────────
        for num_fila, fila in enumerate(filas_f1, start=1):
            factura = get_campo(fila, f1.IDX_FACTURA)
            desc_evento = get_campo(fila, 101)  # Campo 102

            if not desc_evento:
                continue

            analisis = self._analizar_campo_102(desc_evento)

            if analisis["es_conductor"]:
                # G01: Verificar que campos de conductor esten llenos
                # Pero si la victima es el conductor Y el vehiculo se dio a la fuga,
                # los datos del conductor son los de la victima, ya diligenciados
                texto_upper = get_campo(fila, 101).upper()
                es_fuga = "SE DA A LA FUGA" in texto_upper or "HUYE" in texto_upper
                
                conductor_vacio = []
                for idx, nombre in [(53, "Ape1 Conductor"), (55, "Nom1 Conductor"),
                                     (57, "TipoDoc Conductor"), (58, "NumDoc Conductor")]:
                    if not get_campo(fila, idx):
                        conductor_vacio.append(nombre)
                if conductor_vacio and not es_fuga:
                    self._add("G01", "CAMPO_102", "ERROR", "2103",
                              factura=factura, linea=num_fila, campo="Conductor",
                              mensaje=f"Campo 102 menciona que la victima es 'conductor' pero faltan: {', '.join(conductor_vacio)}.",
                              sugerencia="Completa los datos del conductor (campos 54-63).")
                elif conductor_vacio and es_fuga:
                    self._add("G01", "CAMPO_102", "ADVERTENCIA", "2103",
                              factura=factura, linea=num_fila, campo="Conductor",
                              mensaje=f"Faltan datos del conductor ({', '.join(conductor_vacio)}), pero el vehiculo se dio a la fuga.",
                              sugerencia="Si no se identifico al conductor, dejar vacio es aceptable.")

                # G02: Verificar coherencia con estado aseguramiento
                est_aseg = get_campo(fila, 27)
                placa_f1 = get_campo(fila, 29)
                placa_102 = analisis.get("placa_detectada", "")
                if placa_102 and placa_f1 and placa_102.upper() != placa_f1.upper():
                    self._add("G02", "CAMPO_102", "ADVERTENCIA", "2103",
                              factura=factura, linea=num_fila, campo="Placa",
                              valor_actual=f"F1={placa_f1}",
                              valor_esperado=f"Campo102={placa_102}",
                              mensaje=f"Placa en campo 102 ({placa_102}) no coincide con F1[30] ({placa_f1}).",
                              sugerencia="Verifica que la placa del vehiculo sea correcta.")
                if analisis["menciona_vehiculo"] and not placa_f1 and est_aseg in {"1", "2", "4", "6", "7", "8"}:
                    self._add("G02", "CAMPO_102", "ADVERTENCIA", "2103",
                              factura=factura, linea=num_fila, campo="Placa",
                              mensaje="Campo 102 menciona vehiculo pero F1[30] (placa) esta vacio.",
                              sugerencia="Registra la placa del vehiculo.")

            elif analisis["es_peaton"]:
                # Si es peaton, verificar coherencia con estado aseguramiento
                est_aseg = get_campo(fila, 27)
                placa_f1 = get_campo(fila, 29)
                # Si hay placa identificada, el estado aseguramiento es correcto
                # (el vehiculo que lo atropello tiene placa)
                if est_aseg in {"1", "2", "4", "6", "7", "8"} and not placa_f1:
                    # Sin placa pero con estado aseguramiento != fantasma -> inconsistente
                    self._add("G01", "CAMPO_102", "ADVERTENCIA", "2103",
                              factura=factura, linea=num_fila, campo="Estado Aseguramiento",
                              valor_actual=est_aseg,
                              mensaje="Campo 102 dice 'peaton' y no hay placa, pero Estado Aseguramiento=" + est_aseg + " indica vehiculo.",
                              sugerencia="Si el vehiculo se dio a la fuga, Estado Aseguramiento debe ser 3 (fantasma).")

        # ─── G03: CUPS faltante ──────────────────────────────────
        # Solo verificar si hay codigos SOAT validos (en tabla honorarios) en F2
        facturas_con_soat = set()
        for fila in filas_f2:
            tipo = get_campo(fila, f2.IDX_TIPO)
            codigo = get_campo(fila, f2.IDX_CODIGO)
            if tipo == "2" and codigo:
                # Solo cuenta si es un SOAT valido (en BD honorarios)
                es_soat = False
                if _DB_DISPONIBLE:
                    try:
                        datos = obtener_datos_honorario(codigo)
                        if datos:
                            es_soat = True
                    except Exception:
                        pass
                if es_soat:
                    factura = get_campo(fila, f2.IDX_FACTURA)
                    if factura:
                        facturas_con_soat.add(factura)

        for factura in facturas_con_soat:
            if factura not in f1_por_factura:
                continue
            num_fila, fila_f1 = f1_por_factura[factura]
            cups_hosp = get_campo(fila_f1, 37)  # cod_cups_hospitalizacion
            cups_ppal = get_campo(fila_f1, 39)  # cod_cups_quirurgico_principal

            if not cups_hosp and not cups_ppal:
                self._add("G03", "CUPS", "ADVERTENCIA", "2108",
                          factura=factura, linea=num_fila, campo="CUPS",
                          mensaje="Hay codigos SOAT en FURIPS2 pero FURIPS1 no tiene CUPS de hospitalizacion (F1[38]) ni CUPS quirurgico principal (F1[40]).",
                          sugerencia="Registra el codigo CUPS en F1[38] o F1[40].")

        # ─── G04-G08: Camas -> CUPS ──────────────────────────────
        # Buscar codigos de cama en FURIPS2
        camas_encontradas: Dict[str, set] = {}  # factura -> {codigos_cama}

        for fila in filas_f2:
            codigo = get_campo(fila, f2.IDX_CODIGO)
            if codigo in MAPA_CAMAS_A_CUPS:
                factura = get_campo(fila, f2.IDX_FACTURA)
                if factura:
                    camas_encontradas.setdefault(factura, set()).add(codigo)

        for factura, codigos_cama in camas_encontradas.items():
            if factura not in f1_por_factura:
                continue
            num_fila, fila_f1 = f1_por_factura[factura]
            cups_f1 = get_campo(fila_f1, 37)  # Campo 38: cod_cups_hospitalizacion

            for cod_cama in codigos_cama:
                info = MAPA_CAMAS_A_CUPS[cod_cama]
                cups_esperado = info["cups"]
                desc_esperada = info["desc"]

                if cups_f1 != cups_esperado:
                    regla_id = f"G0{4 + list(MAPA_CAMAS_A_CUPS.keys()).index(cod_cama)}"
                    self._add("G04", "CAMAS_CUPS", "ERROR", "2108",
                              factura=factura, linea=num_fila, campo="CUPS Hosp.",
                              valor_actual=cups_f1 or "(vacio)",
                              valor_esperado=cups_esperado,
                              mensaje=f"Codigo cama {cod_cama} en FURIPS2 requiere CUPS {cups_esperado} ({desc_esperada}) en F1[38], pero esta '{cups_f1 or 'vacio'}'.",
                              sugerencia=f"Registra {cups_esperado} en F1[38].")

        # Tambien buscar en descripciones de F2 (pueden mencionar camas sin codigo)
        for fila in filas_f2:
            descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper()
            factura = get_campo(fila, f2.IDX_FACTURA)
            if not factura or factura not in f1_por_factura:
                continue

            for cod_cama, info in MAPA_CAMAS_A_CUPS.items():
                # Si la descripcion menciona "CAMA" y el CUPS no coincide
                if ("CAMA" in descripcion or "HABITACION" in descripcion or "INTERNACION" in descripcion):
                    num_fila_f1, fila_f1 = f1_por_factura[factura]
                    cups_f1 = get_campo(fila_f1, 37)
                    if not cups_f1:
                        self._add("G08", "CAMAS_CUPS", "ADVERTENCIA", "2108",
                                  factura=factura, campo="CUPS Hosp.",
                                  mensaje=f"FURIPS2 menciona cama/habitacion pero F1[38] (CUPS hospitalizacion) esta vacio.",
                                  sugerencia="Registra el CUPS correspondiente en F1[38] (ej: 10A001, 10A002, 10A003, 10A004).")
                        break  # Solo una advertencia por factura

    # ═══════════════════════════════════════════════════════════════
    # CATEGORÍA I: Verificación contra Facturas PDF (OCR)
    # ═══════════════════════════════════════════════════════════════

    def _validar_contra_pdfs(self, filas_f2: List[List[str]], invoice_dir: str,
                              max_pdfs: int = 99999):
        """Compara items de facturas PDF contra lineas de FURIPS2 usando OCR."""
        if not invoice_dir or not os.path.isdir(invoice_dir):
            return

        self.log(f"[VALIDADOR] Verificando facturas PDF en {invoice_dir} (max {max_pdfs})...")

        # Agrupar lineas F2 por factura
        f2_por_factura: Dict[str, List[tuple]] = {}
        for num_fila, fila in enumerate(filas_f2, start=1):
            factura = get_campo(fila, f2.IDX_FACTURA)
            if factura:
                f2_por_factura.setdefault(factura, []).append((num_fila, fila))

        # Obtener lista de PDFs disponibles
        from services.ocr_service import buscar_pdf_factura
        try:
            from services.ocr_service import extraer_datos_factura_vision
            _OCR_DISPONIBLE = True
        except Exception:
            self.log("[VALIDADOR] OCR Vision no disponible, omitiendo verificacion PDF.", "ADVERTENCIA")
            return

        procesados = 0
        ocr_cache: Dict[str, Dict] = {}

        for factura in sorted(f2_por_factura.keys()):
            if procesados >= max_pdfs:
                self.log(f"[VALIDADOR] Limite de {max_pdfs} PDFs alcanzado.", "INFO")
                break

            ruta_pdf = buscar_pdf_factura(invoice_dir, factura)
            if not ruta_pdf:
                continue

            procesados += 1
            self.log(f"[VALIDADOR] PDF {procesados}/{max_pdfs}: {os.path.basename(ruta_pdf)}")

            # Extraer datos del PDF (con cache)
            if ruta_pdf in ocr_cache:
                datos_ocr = ocr_cache[ruta_pdf]
            else:
                try:
                    datos_ocr = extraer_datos_factura_vision(ruta_pdf)
                    ocr_cache[ruta_pdf] = datos_ocr
                except Exception as e:
                    self.log(f"[VALIDADOR] Error OCR en {os.path.basename(ruta_pdf)}: {e}", "ADVERTENCIA")
                    continue

            if "error" in datos_ocr:
                continue

            # ─── R060: Verificar numero de factura ────────────────
            num_factura_ocr = str(datos_ocr.get("numero_factura") or "").strip().upper()
            if num_factura_ocr and num_factura_ocr != factura.upper():
                # Buscar si el numero del PDF corresponde a OTRA factura en F2
                if num_factura_ocr in f2_por_factura:
                    self._add("I01", "PDF_OCR", "ADVERTENCIA", "2108",
                              factura=factura,
                              valor_actual=factura,
                              valor_esperado=num_factura_ocr,
                              mensaje=f"PDF '{os.path.basename(ruta_pdf)}' declara factura {num_factura_ocr} pero el nombre sugiere {factura}.",
                              sugerencia="Verifica que el PDF corresponda a la factura correcta.")
                else:
                    self._add("I01", "PDF_OCR", "ERROR", "2108",
                              factura=factura,
                              valor_actual=factura,
                              valor_esperado=num_factura_ocr,
                              mensaje=f"El numero de factura en el PDF ({num_factura_ocr}) no coincide con FURIPS ({factura}).",
                              sugerencia="Verifica que el PDF corresponda a esta factura.")

            # ─── R061/R062: Comparar items ────────────────────────
            items_ocr = datos_ocr.get("TABLA_DE_ITEMS", []) or []
            if not items_ocr:
                self._add("I02", "PDF_OCR", "ADVERTENCIA", "2108",
                          factura=factura,
                          mensaje=f"PDF '{os.path.basename(ruta_pdf)}' no tiene items detectables por OCR.",
                          sugerencia="Verifica que la factura sea legible y contenga tabla de items.")
                continue

            # Construir set de codigos y descripciones en F2
            codigos_f2 = set()
            descs_f2 = set()
            total_f2 = 0
            for num_fila, fila in f2_por_factura.get(factura, []):
                cod = get_campo(fila, f2.IDX_CODIGO).strip()
                desc = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
                vtf = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
                if cod:
                    codigos_f2.add(cod)
                if desc:
                    descs_f2.add(desc[:40])  # primeros 40 chars
                total_f2 += vtf

            # R062: Comparar totales
            total_ocr = 0
            items_sin_match = 0
            items_con_match = 0

            for item in items_ocr[:50]:  # max 50 items
                cod_ocr = str(item.get("codigo") or "").strip()
                desc_ocr = str(item.get("descripcion") or "").upper().strip()
                try:
                    valor_ocr = int(float(str(item.get("valor_total") or "0")))
                except Exception:
                    valor_ocr = 0
                total_ocr += valor_ocr

                # Buscar match en F2
                encontrado = False
                if cod_ocr and cod_ocr in codigos_f2:
                    encontrado = True
                elif desc_ocr and any(desc_ocr[:30] in d for d in descs_f2):
                    encontrado = True
                elif desc_ocr and any(d[:30] in desc_ocr for d in descs_f2):
                    encontrado = True

                if encontrado:
                    items_con_match += 1
                else:
                    items_sin_match += 1

            # Reportar items sin match
            if items_sin_match > 0:
                pct_sin_match = int(items_sin_match / max(len(items_ocr), 1) * 100)
                if pct_sin_match > 50:
                    self._add("I03", "PDF_OCR", "ERROR", "2108",
                              factura=factura,
                              valor_actual=f"{items_con_match}/{len(items_ocr)} coinciden",
                              mensaje=f"Solo {items_con_match} de {len(items_ocr)} items del PDF tienen correspondencia en FURIPS2 ({pct_sin_match}% sin match).",
                              sugerencia="Verifica que todos los items facturados esten registrados en FURIPS2.")
                elif items_sin_match > 0:
                    self._add("I03", "PDF_OCR", "ADVERTENCIA", "2108",
                              factura=factura,
                              valor_actual=f"{items_con_match}/{len(items_ocr)} coinciden",
                              mensaje=f"{items_sin_match} de {len(items_ocr)} items del PDF no se encontraron en FURIPS2.",
                              sugerencia="Revisa los items sin correspondencia en el reporte detallado.")

            # R062: Comparar valor total
            if total_ocr > 0 and total_f2 > 0:
                diff_pct = abs(total_ocr - total_f2) / max(total_ocr, 1) * 100
                if diff_pct > 20:
                    self._add("I04", "PDF_OCR", "ERROR", "2108",
                              factura=factura,
                              valor_actual=f"F2={total_f2:,}",
                              valor_esperado=f"PDF={total_ocr:,}",
                              mensaje=f"Diferencia de valores >20%: FURIPS2={total_f2:,} vs PDF={total_ocr:,} ({diff_pct:.0f}%).",
                              sugerencia="Verifica los valores facturados contra la factura fisica.")
                elif diff_pct > 5:
                    self._add("I04", "PDF_OCR", "ADVERTENCIA", "2108",
                              factura=factura,
                              valor_actual=f"F2={total_f2:,}",
                              valor_esperado=f"PDF={total_ocr:,}",
                              mensaje=f"Diferencia de valores: FURIPS2={total_f2:,} vs PDF={total_ocr:,} ({diff_pct:.0f}%).",
                              sugerencia="Revisa si hay items faltantes o valores incorrectos.")

            self.log(f"[VALIDADOR]   {items_con_match}/{len(items_ocr)} items coinciden, "
                     f"total F2={total_f2:,} vs PDF={total_ocr:,}")

    # ═══════════════════════════════════════════════════════════════
    # Orquestador
    # ═══════════════════════════════════════════════════════════════

    def ejecutar(self, ruta_furips1: str, ruta_furips2: str,
                 invoice_dir: Optional[str] = None,
                 job_id: Optional[str] = None) -> Dict:
        inicio = time.perf_counter()
        if not job_id:
            import uuid
            job_id = str(uuid.uuid4())[:8]

        self.log(f"--- Iniciando Validación Pre-Envío Job {job_id} ---")
        self.findings = []
        self._counts = {"passed": 0, "advertencias": 0, "errors": 0}
        self._ia_llamadas = 0

        # Validar nombres de archivo
        try:
            self._validar_nombres_archivo(ruta_furips1, ruta_furips2)
            self.log("[VALIDADOR] Nombres de archivo validados.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error en nombres de archivo: {e}", "ERROR")

        # Cargar archivos
        try:
            filas_f1 = parsear_furips(ruta_furips1, f1.NUM_COLUMNAS) or []
            filas_f2 = parsear_furips(ruta_furips2, f2.NUM_COLUMNAS) or []
            self.log(f"[VALIDADOR] FURIPS1: {len(filas_f1)} líneas, FURIPS2: {len(filas_f2)} líneas.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error al cargar archivos: {e}", "ERROR")
            return self._build_result(job_id, time.perf_counter() - inicio, str(e))

        if not filas_f1:
            self._add("B01", "ESTRUCTURA_F1", "ERROR", "022",
                      mensaje="FURIPS1 está vacío o no se pudo leer.")
        if not filas_f2:
            self._add("C01", "ESTRUCTURA_F2", "ERROR", "022",
                      mensaje="FURIPS2 está vacío o no se pudo leer.")

        # Construir set de facturas F1
        facturas_f1 = set()
        for fila in filas_f1:
            f = get_campo(fila, f1.IDX_FACTURA)
            if f:
                facturas_f1.add(f)

        # Ejecutar validaciones
        try:
            self._validar_estructura_f1(filas_f1)
            self.log("[VALIDADOR] Estructura FURIPS1 validada.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error validando F1: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        try:
            self._validar_estructura_f2(filas_f2, facturas_f1)
            self.log("[VALIDADOR] Estructura FURIPS2 validada.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error validando F2: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        try:
            self._validar_coherencia_f1_f2(filas_f1, filas_f2)
            self.log("[VALIDADOR] Coherencia F1<->F2 validada.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error en coherencia: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        try:
            self._validar_fechas_f1(filas_f1)
            self.log("[VALIDADOR] Fechas validadas.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error validando fechas: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        # ─── Fase 2: Bloques Quirurgicos y Tipos de Servicio ──────
        try:
            self._validar_bloques_quirurgicos(filas_f2)
            self.log("[VALIDADOR] Bloques quirurgicos validados.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error en bloques quirurgicos: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        try:
            self._validar_tipos_servicio(filas_f2)
            self.log("[VALIDADOR] Tipos de servicio validados.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error en tipos de servicio: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        # ─── Fase 3: Reglas Especiales (IA campo 102, CUPS, Camas) ──
        try:
            self._validar_reglas_especiales(filas_f1, filas_f2)
            self.log("[VALIDADOR] Reglas especiales (campo 102, CUPS, camas) validadas.")
        except Exception as e:
            self.log(f"[VALIDADOR] Error en reglas especiales: {e}", "ERROR")
            self.log(traceback.format_exc(), "DEBUG")

        # ─── Fase 4: Verificacion OCR contra facturas PDF ─────────
        if invoice_dir and os.path.isdir(invoice_dir):
            try:
                self._validar_contra_pdfs(filas_f2, invoice_dir)
                self.log("[VALIDADOR] Verificacion contra PDFs completada.")
            except Exception as e:
                self.log(f"[VALIDADOR] Error en verificacion PDFs: {e}", "ERROR")
                self.log(traceback.format_exc(), "DEBUG")
        else:
            self.log("[VALIDADOR] Sin carpeta de facturas PDF. Omitiendo verificacion OCR.")

        return self._build_result(job_id, time.perf_counter() - inicio)

    def _build_result(self, job_id: str, duracion: float, error: str = "") -> Dict:
        duracion_humana = self._format_duracion(duracion)

        # Resumen por factura
        por_factura: Dict[str, Dict] = {}
        for f in self.findings:
            factura = f.get("factura") or "GLOBAL"
            if factura not in por_factura:
                por_factura[factura] = {"errors": 0, "advertencias": 0, "findings": []}
            if f["severity"] == "ERROR":
                por_factura[factura]["errors"] += 1
            elif f["severity"] == "ADVERTENCIA":
                por_factura[factura]["advertencias"] += 1
            por_factura[factura]["findings"].append(f)

        return {
            "job_id": job_id,
            "status": "completed" if not error else "error",
            "error": error,
            "total_rules_executed": len(self.findings),
            "passed": self._counts["passed"],
            "advertencias": self._counts["advertencias"],
            "errors": self._counts["errors"],
            "findings": self.findings,
            "resumen_por_factura": por_factura,
            "duracion_segundos": round(duracion, 2),
            "duracion_humana": duracion_humana,
        }
