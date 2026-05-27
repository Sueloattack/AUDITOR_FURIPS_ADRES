from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import List, Optional, Tuple

from services.excel_reader import Glosa
from services.parser import get_campo
from schemas import furips2_schema as f2


NON_PROC_2108_ALLOWED = {
    "MEDICAMENTOS",
    "MEDICAMENTO",
    "DISPOSITIVOS MEDICOS",
    "DISPOSITIVO MEDICO",
    "MATERIAL DE OSTEOSINTESIS",
    "OSTEOSINTESIS",
    "INSUMO",
    "INSUMOS",
}

EXTERNAL_SUPPORT_PATTERNS = [
    r"ORDEN MEDICA",
    r"FORMULA MEDICA",
    r"EPICRISIS",
    r"HISTORIA CLINICA",
    r"EVOLUCION",
    r"NOTA OPERATORIA",
    r"PROTOCOLO OPERATORIO",
    r"REPORTE QUIRURGICO",
    r"STICKER",
    r"SERIAL",
    r"LOTE",
    r"INVIMA",
    r"REGISTRO SANITARIO",
    r"SOPORTE DE IMPLANTE",
    r"ETIQUETA DEL IMPLANTE",
    r"REMISION",
    r"RESULTADO DE PATOLOGIA",
    r"MEDIDAS EXACTAS",
    r"DIFERENTES MEDIDAS",
    r"MAS DE 1 PRESENTACION",
]

TYPE_SERVICE_PATTERNS = [
    r"TIPO DE SERVICIO",
    r"RELACIONADO COMO EL TIPO DE SERVICIO",
    r"INCONSISTENTE CON .* TIPO DE SERVICIO",
    r"REGISTRADO COMO EL TIPO DE SERVICIO",
]

TYPE3_PATTERNS = [r"TRANSPORTE PRIMARIO", r"AMBULANCIA BASICA", r"TRASLADO PRIMARIO"]
TYPE4_PATTERNS = [r"INTERINSTITUCION", r"TRANSPORTE SECUNDARIO", r"TRASLADO DE AMBULANCIA", r"AMBULANCIA MEDICALIZADA"]
TYPE5_PATTERNS = [
    r"NUTRICION ENTERAL",
    r"NUTRICION PARENTERAL",
    r"FORMULA MAGISTRAL",
    r"FORMULA PEDIATRICA",
    r"BOLSA DE NUTRICION",
    r"SUPLEMENTO NUTRICIONAL",
    r"ALIMENTO PARA PROPOSITOS MEDICOS",
    r"\bPIVOT\b",
    r"NUTRICION",
]
TYPE7_TRUE_PATTERNS = [
    r"OSTEOSINTESIS",
    r"HTA NANO",
    r"\bTORNILLO\b",
    r"\bPLACA\b",
    r"\bCLAVO\b",
    r"\bPIN\b",
    r"KIRSCHNER",
    r"FIBERWIRE",
    r"\bANCLA\b",
    r"\bARANDELA\b",
    r"TUTOR EXTERNO",
    r"\bALAMBRE\b",
    r"CERCLAJE",
    r"FIJADOR",
    r"CANULAD",
    r"PROTESIS DE OSTEOSINTESIS",
    r"BASTONES? DE HOFFMAN",
]
TYPE6_PATTERNS = [
    r"AQUACEL",
    r"APOSITO",
    r"VENDA",
    r"SONDA",
    r"CATETER",
    r"JERINGA",
    r"\bBRACE\b",
    r"MULETA",
    r"BASTON",
    r"CORSET",
    r"MEDIA HOMBRE",
    r"MEDIA CALCETIN",
    r"MUNEQUERA",
    r"ORTESIS",
    r"FERULA",
    r"DRENAJE",
    r"BOLSA DE COLOSTOMIA",
    r"STENT",
    r"FILTRO",
    r"\bMALLA\b",
    r"\bGASA\b",
    r"COMPRESA",
    r"ESPUMA",
    r"HIDROFIBRA",
    r"YELCO",
    r"MACROGOTEO",
    r"LLAVE DE TRES VIAS",
    r"CONECTOR CLAVE",
    r"CANULA",
    r"SONDA NASOGASTRICA",
    r"CYSTOFLO",
    r"CUELLO RIGIDO",
    r"FILADELFIA",
    r"AMBU",
    r"TUBO ENDOTRAQUEAL",
    r"SUJETADOR DE TUBO",
    r"SONDA DE SUCCION",
    r"PELICULA TRANSPARENTE",
    r"AGUJA HIPODERMICA",
    r"AGUJA ESPINAL",
    r"GUIA DE ENTUBACION",
    r"ZAPATO PARA YESO",
    r"PLEUROVAC",
    r"EQUIPO BOMBA",
    r"EXTENSION DE ANESTESIA",
    r"TUBO TRAMPA",
    r"INCENTIVO RESPIRATORIO",
    r"MATRIZ OSEA DESMINERALIZADA",
    r"TROCAR",
    r"BALON CIFOPLASTIA",
    r"CEMENTO VERTEBROPLASTIA",
    r"KIT DE HERRAMIENTAS",
    r"CABESTRILLO",
    r"CAMINADOR",
    r"SILLA DE RUEDAS",
    r"SISTEMA DE FIJAC",
    r"MENISCAL",
    r"SISTEMA DE GESTION DE FLUIDOS",
    r"SISTEMA DE GASTION DE FLUIDOS",
    r"SUPER SUTURA",
]
TYPE1_PATTERNS = [
    r"AMPOLLA",
    r"TABLETA",
    r"CAPSULA",
    r"JARABE",
    r"SUSPENSION",
    r"INYECTABLE",
    r"\bVIAL\b",
    r"HEPARINA",
    r"MEROPENEM",
    r"CEFTRIAXONA",
    r"DEXAMETASONA",
    r"CLINDAMICINA",
    r"VANCOMICINA",
    r"PARACETAMOL",
    r"TRAMADOL",
    r"ALCOHOL",
    r"ONDANSETRON",
    r"OMEPRAZOL",
    r"DIPIRONA",
    r"CEFAZOLINA",
    r"NAPROXENO",
    r"PREGABALINA",
    r"TAPENTADOL",
    r"LORAZEPAM",
    r"QUETIAPINA",
    r"NOREPINEFRINA",
    r"VASOPRESINA",
    r"MIDAZOLAM",
    r"FENTANYL",
    r"ACIDO TRANEXAMICO",
    r"SULBACTAM",
    r"RINGER",
    r"CLORURO DE SODIO",
    r"TOXOIDE TETANICO",
    r"DEXMEDETOMIDINA",
    r"POTASIO CLORURO",
    r"LIDOCAINA",
    r"RIFAMICINA",
    r"XENETIX",
]
TYPE2_PATTERNS = [
    r"CURACION",
    r"RADIOGRAFIA",
    r"TOMOGRAFIA",
    r"RESONANCIA",
    r"ECOGRAFIA",
    r"CONSULTA",
    r"TERAPIA",
    r"CIRUGIA",
    r"GLUCOMETRIA",
    r"ELECTROCARDIOGRAMA",
    r"PORTATILES",
    r"HABITACION",
    r"SALA ESPECIAL",
    r"SUERO ORINA Y OTROS",
    r"CUADRO HEMATICO",
]
TYPE8_PATTERNS = [r"NO INCLUIDO EN EL MANUAL TARIFARIO", r"NO INCLUIDO EN EL MANUAL", r"\bNO PBS\b", r"\bNO POS\b"]


@dataclass
class DecisionTipoServicio:
    estado: str
    accion: str
    nuevo_tipo: Optional[str]
    matched_index: Optional[int]
    motivo: str
    confianza: str
    reglas: List[str]


@dataclass
class ResultadoTipoServicio:
    filas_f2: List[List[str]]
    estado: str
    accion: str
    detalle: str
    confianza: str
    reglas: List[str]
    matched_index: Optional[int]
    codigo_elemento: str
    tipo_anterior: str
    tipo_nuevo: str


class GlosaTipoServicioProcessor:
    def aplica_a_glosa(self, glosa: Glosa) -> bool:
        codigo = str(glosa.codigo_glosa or "").strip()
        tipo_elemento = self._norm_text(glosa.datos_extra.get("tipo_elemento", ""))
        if codigo == "2110":
            return True
        return codigo == "2108" and tipo_elemento in NON_PROC_2108_ALLOWED

    def procesar(self, glosa: Glosa, filas_f2: List[List[str]]) -> ResultadoTipoServicio:
        if str(glosa.codigo_glosa or "").strip() == "2110":
            decision = self._resolve_glosa_2110(glosa, filas_f2)
        else:
            decision = self._resolve_glosa_2108_nonproc(glosa, filas_f2)

        filas_out = [list(fila) for fila in filas_f2]
        codigo_elemento = ""
        tipo_anterior = ""
        if decision.matched_index is not None and 0 <= decision.matched_index < len(filas_f2):
            fila_match = filas_f2[decision.matched_index]
            codigo_elemento = get_campo(fila_match, f2.IDX_CODIGO)
            tipo_anterior = get_campo(fila_match, f2.IDX_TIPO)

        if decision.accion == "CAMBIAR_TIPO" and decision.matched_index is not None and decision.nuevo_tipo:
            filas_out[decision.matched_index][f2.IDX_TIPO] = str(decision.nuevo_tipo)

        reglas_txt = f" | Reglas: {', '.join(decision.reglas)}" if decision.reglas else ""
        detalle = f"{decision.motivo}{reglas_txt}"
        return ResultadoTipoServicio(
            filas_f2=filas_out,
            estado=decision.estado,
            accion=decision.accion,
            detalle=detalle,
            confianza=decision.confianza,
            reglas=decision.reglas,
            matched_index=decision.matched_index,
            codigo_elemento=codigo_elemento,
            tipo_anterior=tipo_anterior,
            tipo_nuevo=str(decision.nuevo_tipo or ""),
        )

    def _resolve_glosa_2110(self, glosa: Glosa, filas_f2: List[List[str]]) -> DecisionTipoServicio:
        target_type, type_rules, confidence = self._infer_target_service_type(
            str(glosa.datos_extra.get("descripcion_elemento", "") or ""),
            str(glosa.datos_extra.get("tipo_elemento", "") or ""),
            str(glosa.descripcion or ""),
        )
        if not target_type:
            return DecisionTipoServicio(
                estado="REQUIERE_REVISION",
                accion="TIPO_DESTINO_NO_INFERIBLE",
                nuevo_tipo=None,
                matched_index=None,
                motivo="No se pudo inferir con seguridad el tipo de servicio correcto.",
                confianza="baja",
                reglas=type_rules,
            )

        idx, match_rules = self._match_candidate_line(glosa, filas_f2, target_type=target_type)
        if idx is None:
            return DecisionTipoServicio(
                estado="REQUIERE_REVISION",
                accion="SIN_MATCH_UNICO",
                nuevo_tipo=None,
                matched_index=None,
                motivo="No se pudo identificar una unica linea a corregir en FURIPS.",
                confianza="baja",
                reglas=match_rules + type_rules,
            )

        current_type = get_campo(filas_f2[idx], f2.IDX_TIPO)
        if current_type == target_type:
            return DecisionTipoServicio(
                estado="SUBSANADO_FIRME",
                accion="SIN_CAMBIO_YA_CORRECTO",
                nuevo_tipo=target_type,
                matched_index=idx,
                motivo=f"La linea ya esta en el tipo correcto ({target_type}).",
                confianza=confidence,
                reglas=match_rules + type_rules + ["TIPO_YA_CORRECTO"],
            )

        return DecisionTipoServicio(
            estado="SUBSANADO_FIRME",
            accion="CAMBIAR_TIPO",
            nuevo_tipo=target_type,
            matched_index=idx,
            motivo=f"Cambiar tipo de servicio de {current_type} a {target_type}.",
            confianza=confidence,
            reglas=match_rules + type_rules,
        )

    def _resolve_glosa_2108_nonproc(self, glosa: Glosa, filas_f2: List[List[str]]) -> DecisionTipoServicio:
        tipo_elemento = self._norm_text(glosa.datos_extra.get("tipo_elemento", ""))
        if tipo_elemento not in NON_PROC_2108_ALLOWED:
            return DecisionTipoServicio(
                estado="REQUIERE_REVISION",
                accion="TIPO_ELEMENTO_NO_APLICA",
                nuevo_tipo=None,
                matched_index=None,
                motivo="Esta 2108 no corresponde a la ruta no quirurgica segura.",
                confianza="baja",
                reglas=["RUTA_NO_QUIRURGICA_NO_APLICA"],
            )

        if self._requires_more_supports(glosa.descripcion):
            return DecisionTipoServicio(
                estado="NO_SUBSANABLE_AUTOMATICO",
                accion="REQUIERE_MAS_SOPORTES",
                nuevo_tipo=None,
                matched_index=None,
                motivo="La glosa solicita soportes adicionales distintos a la factura.",
                confianza="alta",
                reglas=["GLOSA_PIDE_MAS_SOPORTES"],
            )

        if self._is_type_service_issue(glosa.descripcion):
            decision = self._resolve_glosa_2110(glosa, filas_f2)
            decision.reglas = ["2108_REDIRIGIDA_A_CAMBIO_TIPO"] + decision.reglas
            return decision

        target_type, type_rules, confidence = self._infer_target_service_type(
            str(glosa.datos_extra.get("descripcion_elemento") or ""),
            str(glosa.datos_extra.get("tipo_elemento", "") or ""),
            str(glosa.descripcion or ""),
        )
        if not target_type:
            return DecisionTipoServicio(
                estado="REQUIERE_REVISION",
                accion="TIPO_DESTINO_NO_INFERIBLE",
                nuevo_tipo=None,
                matched_index=idx,
                motivo="No se pudo inferir el tipo destino solo con factura.",
                confianza="baja",
                reglas=type_rules,
            )

        idx, match_rules = self._match_candidate_line(glosa, filas_f2, target_type=target_type)
        if idx is None:
            return DecisionTipoServicio(
                estado="REQUIERE_REVISION",
                accion="SIN_MATCH_UNICO",
                nuevo_tipo=None,
                matched_index=None,
                motivo="No se pudo identificar una unica linea del item en FURIPS.",
                confianza="baja",
                reglas=match_rules + type_rules,
            )

        current_type = get_campo(filas_f2[idx], f2.IDX_TIPO)
        if current_type == target_type:
            return DecisionTipoServicio(
                estado="SUBSANADO_FIRME",
                accion="SIN_CAMBIO_YA_CORRECTO",
                nuevo_tipo=target_type,
                matched_index=idx,
                motivo=f"La linea ya esta en el tipo correcto ({target_type}).",
                confianza=confidence,
                reglas=match_rules + type_rules + ["TIPO_YA_CORRECTO"],
            )

        return DecisionTipoServicio(
            estado="SUBSANADO_FIRME",
            accion="CAMBIAR_TIPO",
            nuevo_tipo=target_type,
            matched_index=idx,
            motivo=f"2108 no quirurgica resuelta como cambio de tipo {current_type} -> {target_type}.",
            confianza=confidence,
            reglas=match_rules + type_rules + ["2108_NO_QUIRURGICA_POR_FACTURA"],
        )

    def _match_candidate_line(
        self,
        glosa: Glosa,
        filas_f2: List[List[str]],
        target_type: Optional[str] = None,
    ) -> Tuple[Optional[int], List[str]]:
        invoice_rows = self._invoice_rows(filas_f2, glosa.factura)
        logs: List[str] = []
        if not invoice_rows:
            return None, ["No hay lineas de esa factura en FURIPS."]

        code = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        desc = self._norm_text(glosa.datos_extra.get("descripcion_elemento") or "")
        valor_glosado = self._to_float(glosa.datos_extra.get("valor_glosado"))
        cantidad_glosada = self._to_float(glosa.datos_extra.get("cantidad_reclamada"))
        source_type = self._infer_reported_service_type(glosa.datos_extra.get("tipo_elemento", ""))

        def exact_value(row: List[str]) -> bool:
            if valor_glosado is None:
                return True
            return abs(self._get_row_total(row) - valor_glosado) < 0.01

        def resolve_multiple(candidates: List[Tuple[int, List[str]]], base_rule: str) -> Tuple[Optional[int], Optional[List[str]]]:
            if len(candidates) == 1:
                return candidates[0][0], [base_rule]
            if len(candidates) > 1:
                idx, extra_rules = self._disambiguate_candidates(
                    candidates,
                    cantidad_glosada=cantidad_glosada,
                    source_type=source_type,
                    target_type=target_type,
                )
                if idx is not None:
                    return idx, [base_rule] + extra_rules
            return None, None

        if code:
            cand = [(idx, row) for idx, row in invoice_rows if get_campo(row, f2.IDX_CODIGO) == code and exact_value(row)]
            idx, rules = resolve_multiple(cand, "MATCH_CODIGO_Y_VALOR")
            if idx is not None:
                return idx, rules or ["MATCH_CODIGO_Y_VALOR"]
            if len(cand) > 1:
                logs.append("Multiples lineas con mismo codigo y valor.")

        if desc:
            cand = [
                (idx, row)
                for idx, row in invoice_rows
                if self._norm_text(get_campo(row, f2.IDX_DESCRIPCION)) == desc and exact_value(row)
            ]
            idx, rules = resolve_multiple(cand, "MATCH_DESCRIPCION_Y_VALOR")
            if idx is not None:
                return idx, rules or ["MATCH_DESCRIPCION_Y_VALOR"]
            if len(cand) > 1:
                logs.append("Multiples lineas con misma descripcion y valor.")

        if code:
            cand = [(idx, row) for idx, row in invoice_rows if get_campo(row, f2.IDX_CODIGO) == code]
            idx, rules = resolve_multiple(cand, "MATCH_CODIGO")
            if idx is not None:
                return idx, rules or ["MATCH_CODIGO"]
            if len(cand) > 1:
                logs.append("Multiples lineas con mismo codigo.")

        if desc:
            cand = [
                (idx, row)
                for idx, row in invoice_rows
                if self._norm_text(get_campo(row, f2.IDX_DESCRIPCION)) == desc
            ]
            idx, rules = resolve_multiple(cand, "MATCH_DESCRIPCION")
            if idx is not None:
                return idx, rules or ["MATCH_DESCRIPCION"]
            if len(cand) > 1:
                logs.append("Multiples lineas con misma descripcion.")

        return None, logs or ["No hubo match unico."]

    def _disambiguate_candidates(
        self,
        candidates: List[Tuple[int, List[str]]],
        cantidad_glosada: Optional[float],
        source_type: Optional[str],
        target_type: Optional[str],
    ) -> Tuple[Optional[int], List[str]]:
        reglas: List[str] = []
        current = list(candidates)

        if cantidad_glosada is not None:
            by_quantity = [
                (idx, row)
                for idx, row in current
                if abs(self._get_row_quantity(row) - cantidad_glosada) < 0.01
            ]
            if len(by_quantity) == 1:
                return by_quantity[0][0], ["MATCH_CANTIDAD"]
            if by_quantity:
                current = by_quantity
                reglas.append("FILTRADO_POR_CANTIDAD")

        if source_type:
            by_source_type = [
                (idx, row)
                for idx, row in current
                if get_campo(row, f2.IDX_TIPO) == source_type
            ]
            if len(by_source_type) == 1:
                return by_source_type[0][0], reglas + ["MATCH_TIPO_REPORTADO"]
            if by_source_type:
                current = by_source_type
                reglas.append("PRIORIZAR_TIPO_REPORTADO")

        if target_type:
            by_pending_type = [
                (idx, row)
                for idx, row in current
                if get_campo(row, f2.IDX_TIPO) != target_type
            ]
            if len(by_pending_type) == 1:
                return by_pending_type[0][0], reglas + ["MATCH_TIPO_AUN_NO_CORREGIDO"]
            if by_pending_type:
                current = by_pending_type
                reglas.append("PRIORIZAR_TIPO_AUN_NO_CORREGIDO")

        if self._all_candidates_equivalent(current):
            return current[0][0], reglas + ["MATCH_PRIMERA_OCURRENCIA_EQUIVALENTE"]

        return None, reglas

    def _all_candidates_equivalent(self, candidates: List[Tuple[int, List[str]]]) -> bool:
        if not candidates:
            return False
        signatures = {
            (
                get_campo(row, f2.IDX_TIPO),
                get_campo(row, f2.IDX_CODIGO),
                self._norm_text(get_campo(row, f2.IDX_DESCRIPCION)),
                get_campo(row, f2.IDX_CANTIDAD),
                get_campo(row, f2.IDX_VLR_UNIT),
                get_campo(row, f2.IDX_VLR_TOTAL),
                get_campo(row, f2.IDX_VLR_RECLAM),
            )
            for _, row in candidates
        }
        return len(signatures) == 1

    def _invoice_rows(self, filas_f2: List[List[str]], factura: str) -> List[Tuple[int, List[str]]]:
        factura_norm = str(factura).strip()
        return [(idx, row) for idx, row in enumerate(filas_f2) if get_campo(row, f2.IDX_FACTURA) == factura_norm]

    def _infer_target_service_type(
        self,
        descripcion_item: str,
        tipo_elemento: str = "",
        descripcion_glosa: str = "",
    ) -> Tuple[Optional[str], List[str], str]:
        desc = self._norm_text(descripcion_item)
        tipo_excel = self._norm_text(tipo_elemento)

        if self._has_any(desc, TYPE4_PATTERNS):
            return "4", ["TIPO_4_POR_TRANSPORTE_SECUNDARIO"], "alta"
        if self._has_any(desc, TYPE3_PATTERNS):
            return "3", ["TIPO_3_POR_TRANSPORTE_PRIMARIO"], "alta"
        if self._has_any(desc, TYPE5_PATTERNS):
            return "5", ["TIPO_5_POR_NUTRICION"], "alta"
        if self._has_any(desc, TYPE6_PATTERNS):
            return "6", ["TIPO_6_POR_DISPOSITIVO"], "alta"
        if self._has_any(desc, TYPE7_TRUE_PATTERNS):
            return "7", ["TIPO_7_POR_OSTEOSINTESIS_REAL"], "alta"
        if self._has_any(desc, TYPE1_PATTERNS):
            return "1", ["TIPO_1_POR_MEDICAMENTO"], "alta"
        if self._has_any(desc, TYPE2_PATTERNS):
            return "2", ["TIPO_2_POR_PROCEDIMIENTO"], "media"
        if self._has_any(desc, TYPE8_PATTERNS):
            return "8", ["TIPO_8_POR_TEXTO_EXPLICITO"], "media"

        tipo_map = {
            "MEDICAMENTOS": "1",
            "MEDICAMENTO": "1",
            "DISPOSITIVOS MEDICOS": "6",
            "DISPOSITIVO MEDICO": "6",
            "MATERIAL DE OSTEOSINTESIS": "7",
            "OSTEOSINTESIS": "7",
            "PROCEDIMIENTOS": "2",
            "PROCEDIMIENTO": "2",
            "TRANSPORTE PRIMARIO": "3",
            "TRANSPORTE SECUNDARIO": "4",
            "NO INCLUIDO MANUAL TARIFARIO": "8",
        }
        if tipo_excel in tipo_map:
            return tipo_map[tipo_excel], ["TIPO_POR_EXCEL_COMO_FALLBACK"], "media"
        if tipo_excel in {"INSUMO", "INSUMOS"}:
            return None, ["INSUMO_NO_SE_ASIGNA_A_5_SIN_NUTRICION"], "baja"
        return None, [], "baja"

    def _infer_reported_service_type(self, tipo_elemento: object) -> Optional[str]:
        tipo_excel = self._norm_text(tipo_elemento)
        tipo_map = {
            "MEDICAMENTOS": "1",
            "MEDICAMENTO": "1",
            "PROCEDIMIENTOS": "2",
            "PROCEDIMIENTO": "2",
            "TRANSPORTE PRIMARIO": "3",
            "TRANSPORTE SECUNDARIO": "4",
            "INSUMO": "5",
            "INSUMOS": "5",
            "DISPOSITIVOS MEDICOS": "6",
            "DISPOSITIVO MEDICO": "6",
            "MATERIAL DE OSTEOSINTESIS": "7",
            "OSTEOSINTESIS": "7",
            "NO INCLUIDO MANUAL TARIFARIO": "8",
        }
        return tipo_map.get(tipo_excel)

    def _requires_more_supports(self, descripcion_glosa: str) -> bool:
        return self._has_any(self._norm_text(descripcion_glosa), EXTERNAL_SUPPORT_PATTERNS)

    def _is_type_service_issue(self, descripcion_glosa: str) -> bool:
        return self._has_any(self._norm_text(descripcion_glosa), TYPE_SERVICE_PATTERNS)

    def _has_any(self, text: str, patterns: List[str]) -> bool:
        return any(re.search(pattern, text) for pattern in patterns)

    def _get_row_total(self, row: List[str]) -> float:
        for idx in (f2.IDX_VLR_RECLAM, f2.IDX_VLR_TOTAL):
            try:
                return float((row[idx] or "0").strip() or 0)
            except Exception:
                continue
        return 0.0

    def _get_row_quantity(self, row: List[str]) -> float:
        try:
            return float((row[f2.IDX_CANTIDAD] or "0").strip() or 0)
        except Exception:
            return 0.0

    def _to_float(self, value: object) -> Optional[float]:
        try:
            if value is None or str(value).strip() == "":
                return None
            return float(value)
        except Exception:
            return None

    def _norm_text(self, value: object) -> str:
        text = "" if value is None else str(value).upper()
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        text = re.sub(r"[^A-Z0-9 ]+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text