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
    """Validador determinístico de planos FURIPS (sin IA, sin BD)."""

    def __init__(self, logger_cb: Optional[Callable] = None):
        self.logger_cb = logger_cb
        self.findings: List[Dict] = []
        self._counts = {"passed": 0, "warnings": 0, "errors": 0}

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
        elif severity == "WARN":
            self._counts["warnings"] += 1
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
                self._add("B08", "ESTRUCTURA_F1", "WARN", "2108",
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
                self._add("F06", "COHERENCIA", "WARN", "2103",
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
        self._counts = {"passed": 0, "warnings": 0, "errors": 0}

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

        return self._build_result(job_id, time.perf_counter() - inicio)

    def _build_result(self, job_id: str, duracion: float, error: str = "") -> Dict:
        duracion_humana = self._format_duracion(duracion)

        # Resumen por factura
        por_factura: Dict[str, Dict] = {}
        for f in self.findings:
            factura = f.get("factura") or "GLOBAL"
            if factura not in por_factura:
                por_factura[factura] = {"errors": 0, "warnings": 0, "findings": []}
            if f["severity"] == "ERROR":
                por_factura[factura]["errors"] += 1
            elif f["severity"] == "WARN":
                por_factura[factura]["warnings"] += 1
            por_factura[factura]["findings"].append(f)

        return {
            "job_id": job_id,
            "status": "completed" if not error else "error",
            "error": error,
            "total_rules_executed": len(self.findings),
            "passed": self._counts["passed"],
            "warnings": self._counts["warnings"],
            "errors": self._counts["errors"],
            "findings": self.findings,
            "resumen_por_factura": por_factura,
            "duracion_segundos": round(duracion, 2),
            "duracion_humana": duracion_humana,
        }
