from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from database.db_connector import (
    buscar_renombre,
    buscar_soat_por_honorario,
    obtener_codigos_grupo,
    obtener_datos_honorario,
    obtener_tarifa,
)
from schemas import furips2_schema as f2
from services.ai_extractor import auditar_resultado_final, extraer_codigos_con_ia
from services.furips2_processor import detectar_porcentaje
from services.glosa_router import get_config_glosa
from services.parser import get_campo
from services.surgical_writer import organizar_bloques_originales, reemplazar_lineas_en_furips2


COMPONENT_PARENT_CODES = {"39201", "39202", "39121", "39111", "39304", "39108"}
STRONG_SOURCES = {"fisico", "ocr", "pdf", "excel", "original", "furips_original"}


@dataclass
class Decision2108:
    codigo_soat_final: str = ""
    codigo_honorario_final: str = ""
    codigo_reemplazar_final: str = ""
    grupo_quirurgico: str = ""
    fuente_padre: str = "inferido"
    fuente_honorario: str = "inferido"
    reglas_aplicadas: list[str] = field(default_factory=list)
    confianza_final: str = "baja"
    requiere_linea_sintetica: bool = False
    requiere_revision_manual: bool = False
    evidencia_padre: str = ""
    evidencia_honorario: str = ""
    notas: str = ""
    datos_honorario: Dict[str, Any] = field(default_factory=dict)
    datos_tarifa: Dict[str, Any] = field(default_factory=dict)
    evidencia_fuerte: bool = False
    tipo_caso: str = "RECONSTRUCCION_DIRECTA"
    motivo_bloqueo: str = ""


@dataclass
class Bloque2108Detectado:
    factura: str
    parent_code: str
    honorario_code: str
    grupo: str
    original_indexes: list[int] = field(default_factory=list)
    current_indexes: list[int] = field(default_factory=list)
    recovered_lines: list[list[str]] = field(default_factory=list)
    synthetic_needed: bool = False
    score_debug: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Resultado2108:
    todas_filas_f2: list[list[str]]
    estado_detallado: str
    justificacion: str
    codigo_soat: str
    codigo_honorario: str
    codigo_reemplazar: str
    reglas_aplicadas: list[str] = field(default_factory=list)
    requiere_revision_manual: bool = False


@dataclass
class ResultadoFactura2108:
    todas_filas_f2: list[list[str]]
    resultados_glosa: list[dict] = field(default_factory=list)


class Glosa2108Processor:
    def __init__(self, log_fn: Optional[Callable[[str, str], None]] = None):
        self.log_fn = log_fn

    def log(self, mensaje: str, nivel: str = "INFO") -> None:
        if self.log_fn:
            self.log_fn(mensaje, nivel)

    def procesar(
        self,
        glosa,
        texto_enriquecido: str,
        todas_filas_f2_original: list[list[str]],
        todas_filas_f2_actual: list[list[str]],
        año: str,
    ) -> Resultado2108:
        extraccion = self.extraer(glosa, texto_enriquecido)
        lineas_original = self._filas_factura_indexadas(todas_filas_f2_original, glosa.factura)
        lineas_actual = self._filas_factura_indexadas(todas_filas_f2_actual, glosa.factura)
        decision = self.normalizar(glosa, extraccion, lineas_original, lineas_actual, año)
        clasificacion = self.clasificar_caso(glosa, decision, lineas_original, lineas_actual, texto_enriquecido)
        if clasificacion:
            return Resultado2108(
                todas_filas_f2=todas_filas_f2_actual,
                estado_detallado=clasificacion["estado_detallado"],
                justificacion=clasificacion["justificacion"],
                codigo_soat=decision.codigo_soat_final,
                codigo_honorario=decision.codigo_honorario_final,
                codigo_reemplazar=decision.codigo_reemplazar_final,
                reglas_aplicadas=decision.reglas_aplicadas,
                requiere_revision_manual=decision.requiere_revision_manual,
            )
        bloque = self.detectar_bloque(glosa, decision, lineas_original, lineas_actual)
        nuevas_lineas, nuevas_filas = self.reconstruir(glosa, decision, bloque, todas_filas_f2_actual, año)
        validacion = self.validar(glosa, decision, bloque, nuevas_lineas, nuevas_filas)

        return Resultado2108(
            todas_filas_f2=nuevas_filas,
            estado_detallado=validacion["estado_detallado"],
            justificacion=validacion["justificacion"],
            codigo_soat=decision.codigo_soat_final,
            codigo_honorario=decision.codigo_honorario_final,
            codigo_reemplazar=decision.codigo_reemplazar_final,
            reglas_aplicadas=decision.reglas_aplicadas,
            requiere_revision_manual=decision.requiere_revision_manual,
        )

    def procesar_factura_procedimientos(
        self,
        glosas_factura,
        texto_enriquecido: str,
        texto_fisico: str,
        todas_filas_f2_original: list[list[str]],
        todas_filas_f2_actual: list[list[str]],
        año: str,
    ) -> ResultadoFactura2108:
        work_rows = [list(fila) for fila in todas_filas_f2_actual]
        resultados: list[dict] = []
        cache_por_bloque: dict[tuple[str, str, str, str], dict] = {}

        for glosa in sorted(glosas_factura, key=lambda item: (item.fila_excel, str(item.datos_extra.get("consecutivo_item") or ""))):
            dedupe_key = (
                str(glosa.datos_extra.get("consecutivo_item") or ""),
                str(glosa.datos_extra.get("codigo_elemento") or "").strip(),
                str(glosa.datos_extra.get("valor_glosado") or 0),
                str(glosa.datos_extra.get("valor_aprobado") or 0),
            )
            if dedupe_key in cache_por_bloque:
                previo = dict(cache_por_bloque[dedupe_key])
                previo["glosa"] = glosa
                previo["fila_excel"] = glosa.fila_excel
                previo["repetida"] = True
                resultados.append(previo)
                continue

            texto_glosa = (
                f"TEXTO GLOSA 2108 PROCEDIMIENTO DE LA FACTURA {glosa.factura}:\n"
                f"- FILA {glosa.fila_excel}\n"
                f"- CODIGO ELEMENTO: {glosa.datos_extra.get('codigo_elemento', '')}\n"
                f"- DESCRIPCION ELEMENTO: {glosa.datos_extra.get('descripcion_elemento', '')}\n"
                f"- CONSECUTIVO ITEM: {glosa.datos_extra.get('consecutivo_item')}\n"
                f"- VALOR GLOSADO: {glosa.datos_extra.get('valor_glosado', 0)}\n"
                f"- VALOR RECLAMADO: {glosa.datos_extra.get('valor_reclamado', 0)}\n"
                f"- TEXTO GLOSA: {glosa.descripcion}\n\n"
            )
            contexto_glosa = f"{texto_glosa}{texto_enriquecido}"

            resultado = self.procesar(
                glosa=glosa,
                texto_enriquecido=contexto_glosa,
                todas_filas_f2_original=todas_filas_f2_original,
                todas_filas_f2_actual=work_rows,
                año=año,
            )
            work_rows = resultado.todas_filas_f2

            detalle = resultado.justificacion
            if resultado.reglas_aplicadas:
                detalle = f"{detalle} | Reglas: {', '.join(resultado.reglas_aplicadas)}"

            payload = {
                "glosa": glosa,
                "fila_excel": glosa.fila_excel,
                "factura": glosa.factura,
                "codigo_glosa": glosa.codigo_glosa,
                "codigo_padre": resultado.codigo_soat,
                "codigo_honorario": resultado.codigo_honorario,
                "estado": resultado.estado_detallado,
                "detalle": detalle,
                "repetida": False,
            }
            cache_por_bloque[dedupe_key] = dict(payload)
            resultados.append(payload)

        return ResultadoFactura2108(
            todas_filas_f2=work_rows,
            resultados_glosa=resultados,
        )

    def extraer(self, glosa, texto_enriquecido: str) -> dict:
        config_glosa = get_config_glosa("2108")
        resultado = extraer_codigos_con_ia(texto_enriquecido, config_glosa)
        resultado.setdefault("fuente_padre", "inferido")
        resultado.setdefault("fuente_honorario", "inferido")
        resultado.setdefault("evidencia_padre", "")
        resultado.setdefault("evidencia_honorario", "")
        return resultado

    def normalizar(
        self,
        glosa,
        extraccion: dict,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
        año: str,
    ) -> Decision2108:
        codigo_soat = str(extraccion.get("codigo_soat_padre") or "").strip()
        codigo_honorario = str(extraccion.get("codigo_honorario_cobrado") or "").strip()
        codigo_reemplazar = str(extraccion.get("codigo_a_reemplazar") or "").strip()
        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        confianza = str(extraccion.get("confianza") or "baja").strip().lower()
        decision = Decision2108(
            codigo_soat_final=codigo_soat,
            codigo_honorario_final=codigo_honorario,
            codigo_reemplazar_final=codigo_reemplazar,
            fuente_padre=str(extraccion.get("fuente_padre") or "inferido"),
            fuente_honorario=str(extraccion.get("fuente_honorario") or "inferido"),
            confianza_final=confianza if confianza in {"alta", "media", "baja"} else "baja",
            requiere_revision_manual=bool(extraccion.get("requires_manual_review")),
            evidencia_padre=str(extraccion.get("evidencia_padre") or ""),
            evidencia_honorario=str(extraccion.get("evidencia_honorario") or ""),
            notas=str(extraccion.get("notas") or ""),
        )

        codigos_original = {get_campo(fila, f2.IDX_CODIGO).strip() for _, fila in lineas_original}
        codigos_actual = {get_campo(fila, f2.IDX_CODIGO).strip() for _, fila in lineas_actual}
        codigos_factura = codigos_original | codigos_actual

        if decision.codigo_soat_final and re.fullmatch(r"39\d{3}", decision.codigo_soat_final):
            if not decision.codigo_honorario_final:
                decision.codigo_honorario_final = decision.codigo_soat_final
                decision.fuente_honorario = decision.fuente_padre
            decision.codigo_soat_final = ""
            decision.reglas_aplicadas.append("CORREGIR_INVERSION_PADRE_HONORARIO")

        if codigo_excel and self._codigo_padre_valido(codigo_excel):
            if decision.codigo_soat_final != codigo_excel:
                decision.reglas_aplicadas.append("PRIORIZAR_CODIGO_EXCEL_GLOSA")
            decision.codigo_soat_final = codigo_excel
            decision.fuente_padre = "excel"
            decision.evidencia_padre = f"Código del Excel de la glosa: {codigo_excel}"
            if not decision.codigo_reemplazar_final:
                decision.codigo_reemplazar_final = codigo_excel

        if codigo_excel and codigo_excel in codigos_factura and not re.fullmatch(r"39\d{3}", codigo_excel):
            if not decision.codigo_soat_final or decision.codigo_soat_final not in codigos_factura:
                decision.codigo_soat_final = codigo_excel
                decision.fuente_padre = "excel"
                decision.evidencia_padre = f"Código del Excel presente en factura: {codigo_excel}"
                decision.reglas_aplicadas.append("PRESERVAR_CODIGO_EXCEL")
            if not decision.codigo_reemplazar_final:
                decision.codigo_reemplazar_final = codigo_excel

        if not decision.codigo_soat_final and decision.codigo_honorario_final:
            valor_ref = self._buscar_valor_codigo(lineas_original, decision.codigo_honorario_final) or self._buscar_valor_codigo(lineas_actual, decision.codigo_honorario_final)
            candidatos = buscar_soat_por_honorario(decision.codigo_honorario_final, valor_ref, año)
            if candidatos:
                elegido = candidatos[0]
                if decision.codigo_reemplazar_final:
                    for candidato in candidatos:
                        if str(candidato.get("codigo_soat") or "").strip() == decision.codigo_reemplazar_final:
                            elegido = candidato
                            break
                decision.codigo_soat_final = str(elegido.get("codigo_soat") or "").strip()
                decision.fuente_padre = "bd"
                decision.evidencia_padre = f"SOAT recuperado desde honorario {decision.codigo_honorario_final}"
                decision.reglas_aplicadas.append("RECUPERAR_SOAT_DESDE_HONORARIO")

        if decision.codigo_soat_final:
            datos_honorario = obtener_datos_honorario(decision.codigo_soat_final) or {}
            decision.datos_honorario = dict(datos_honorario)
            decision.grupo_quirurgico = str(datos_honorario.get("grupo_quirurgico") or "").strip()
            honorario_bd = str(datos_honorario.get("codigo_honorario") or datos_honorario.get("codigo_cirujano") or "").strip()

            if honorario_bd and not decision.codigo_honorario_final:
                decision.codigo_honorario_final = honorario_bd
                decision.fuente_honorario = "bd"
                decision.evidencia_honorario = f"Honorario normativo BD para SOAT {decision.codigo_soat_final}"
                decision.reglas_aplicadas.append("USAR_HONORARIO_NORMATIVO_BD")
            elif honorario_bd and decision.codigo_honorario_final and decision.codigo_honorario_final != honorario_bd:
                if decision.codigo_honorario_final in codigos_factura and self._codigo_es_cirujano_valido(decision.codigo_honorario_final, decision):
                    decision.reglas_aplicadas.append("PRIORIZAR_FISICO_SOBRE_MAGNETICO")
                else:
                    decision.codigo_honorario_final = honorario_bd
                    decision.fuente_honorario = "bd"
                    decision.evidencia_honorario = f"Honorario cirujano normativo BD para SOAT {decision.codigo_soat_final}"
                    decision.reglas_aplicadas.append("DESCARTAR_HONORARIO_NO_CIRUJANO")
                    decision.reglas_aplicadas.append("USAR_HONORARIO_NORMATIVO_BD")

            tarifa = obtener_tarifa(decision.codigo_honorario_final or honorario_bd, año) if (decision.codigo_honorario_final or honorario_bd) else None
            decision.datos_tarifa = dict(tarifa or {})

        if not self._codigo_padre_valido(decision.codigo_soat_final):
            decision.requiere_revision_manual = True
            decision.reglas_aplicadas.append("REQUIERE_REVISION_MANUAL")

        if not decision.grupo_quirurgico:
            decision.requiere_revision_manual = True
            if "REQUIERE_REVISION_MANUAL" not in decision.reglas_aplicadas:
                decision.reglas_aplicadas.append("REQUIERE_REVISION_MANUAL")

        if decision.confianza_final == "alta" and decision.requiere_revision_manual:
            decision.confianza_final = "media"

        decision.evidencia_fuerte = self._tiene_evidencia_fuerte(decision, codigo_excel, lineas_original, lineas_actual)

        return decision

    def clasificar_caso(
        self,
        glosa,
        decision: Decision2108,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
        texto_enriquecido: str,
    ) -> Optional[dict]:
        if not self._codigo_padre_valido(decision.codigo_soat_final):
            decision.tipo_caso = "NO_SUBSANABLE_AUTOMATICO"
            decision.motivo_bloqueo = "No se identificó un código padre válido para reconstrucción automática."
            decision.reglas_aplicadas.append("BLOQUEAR_PADRE_VACIO")
            return self._resultado_bloqueado("NO_SUBSANABLE_AUTOMATICO", decision.motivo_bloqueo, decision)

        if self._codigo_padre_es_componente(decision.codigo_soat_final):
            decision.tipo_caso = "NO_SUBSANABLE_AUTOMATICO"
            decision.motivo_bloqueo = f"El supuesto padre {decision.codigo_soat_final} es un componente, no un procedimiento padre quirúrgico."
            decision.reglas_aplicadas.append("BLOQUEAR_PADRE_COMPONENTE")
            return self._resultado_bloqueado("NO_SUBSANABLE_AUTOMATICO", decision.motivo_bloqueo, decision)

        if self._fisico_contradice_reconstruccion(decision, texto_enriquecido):
            decision.tipo_caso = "FISICO_CONTRADICE_RECONSTRUCCION"
            decision.motivo_bloqueo = "El soporte físico contradice o no respalda la reconstrucción propuesta."
            decision.reglas_aplicadas.append("NO_RECONSTRUIR_SI_EL_FISICO_LO_NIEGA")
            return self._resultado_bloqueado("NO_SUBSANABLE_AUTOMATICO", decision.motivo_bloqueo, decision)

        padres_compatibles = self._buscar_padres_compatibles(decision.grupo_quirurgico, lineas_original, lineas_actual)
        if len(padres_compatibles) > 1 and not self._tiene_ancla_fuerte(decision, glosa, lineas_original, lineas_actual):
            decision.tipo_caso = "AMBIGUO_ENTRE_BLOQUES"
            decision.requiere_revision_manual = True
            decision.reglas_aplicadas.append("AMBIGUO_ENTRE_BLOQUES")
            return self._resultado_bloqueado(
                "REQUIERE_REVISION",
                f"Existen múltiples padres compatibles en la factura ({', '.join(sorted(padres_compatibles))}) y no hay evidencia fuerte para desambiguar.",
                decision,
            )

        if not re.fullmatch(r"39\d{3}", str(decision.codigo_honorario_final or "").strip()):
            decision.requiere_revision_manual = True
            decision.tipo_caso = "REQUIERE_REVISION"
            decision.reglas_aplicadas.append("HONORARIO_NO_IDENTIFICADO")
            return self._resultado_bloqueado(
                "REQUIERE_REVISION",
                "No fue posible identificar con fuerza suficiente el honorario cirujano del bloque.",
                decision,
            )

        if decision.evidencia_fuerte:
            decision.tipo_caso = "RECONSTRUCCION_DIRECTA"
        elif decision.requiere_linea_sintetica:
            decision.tipo_caso = "RECONSTRUCCION_SINTETICA_SEGURA"
        else:
            decision.tipo_caso = "REQUIERE_REVISION"

        return None

    def detectar_bloque(
        self,
        glosa,
        decision: Decision2108,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
    ) -> Bloque2108Detectado:
        direct_codes = {
            code for code in {
                decision.codigo_soat_final,
                decision.codigo_honorario_final,
                decision.codigo_reemplazar_final,
                str(glosa.datos_extra.get("codigo_elemento") or "").strip(),
            }
            if code
        }
        group_codes = obtener_codigos_grupo(decision.grupo_quirurgico) if decision.grupo_quirurgico else set()
        original_anchors = [idx for idx, fila in lineas_original if get_campo(fila, f2.IDX_CODIGO).strip() in direct_codes]
        current_anchors = [idx for idx, fila in lineas_actual if get_campo(fila, f2.IDX_CODIGO).strip() in direct_codes]
        anchor_base = original_anchors or current_anchors

        selected_original: list[tuple[int, list[str]]] = []
        selected_current: list[tuple[int, list[str]]] = []
        score_debug: list[dict] = []

        for idx, fila in lineas_original:
            score, reasons = self._score_line(fila, idx, anchor_base, direct_codes, group_codes, decision)
            if (score >= 4 or self._is_direct_parent_or_honorario(fila, decision)) and not self._es_linea_de_otro_bloque(fila, decision):
                selected_original.append((idx, fila))
            score_debug.append({"scope": "original", "idx": idx, "score": score, "reasons": reasons, "codigo": get_campo(fila, f2.IDX_CODIGO)})

        for idx, fila in lineas_actual:
            score, reasons = self._score_line(fila, idx, current_anchors or anchor_base, direct_codes, group_codes, decision)
            if (score >= 4 or self._is_direct_parent_or_honorario(fila, decision)) and not self._es_linea_de_otro_bloque(fila, decision):
                selected_current.append((idx, fila))
            score_debug.append({"scope": "current", "idx": idx, "score": score, "reasons": reasons, "codigo": get_campo(fila, f2.IDX_CODIGO)})

        bloque_actual = self._seleccionar_bloque_principal(glosa, decision, selected_current)
        bloque_original = self._seleccionar_bloque_principal(glosa, decision, selected_original)

        base_block = bloque_actual or bloque_original
        recovered_lines = [list(fila) for _, fila in base_block]
        recovered_signatures = {self._line_signature(fila) for _, fila in base_block}

        for _, fila in self._complementar_desde_original(decision, recovered_lines, bloque_original):
            signature = self._line_signature(fila)
            if signature not in recovered_signatures:
                recovered_lines.append(list(fila))
                recovered_signatures.add(signature)

        current_indexes = self._resolver_current_indexes_bloque(
            decision,
            lineas_actual,
            bloque_actual,
            recovered_lines,
        )

        synthetic_needed = not any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) > 0
            for fila in recovered_lines
        )

        warnings = []
        if not recovered_lines:
            warnings.append("No se detectaron líneas suficientes para el bloque 2108")
        if synthetic_needed:
            warnings.append("El honorario no está disponible en el estado actual; se intentará reconstrucción controlada")
            decision.requiere_linea_sintetica = True
            if "CREAR_CIRUJANO_SINTETICO" not in decision.reglas_aplicadas:
                decision.reglas_aplicadas.append("CREAR_CIRUJANO_SINTETICO")

        return Bloque2108Detectado(
            factura=glosa.factura,
            parent_code=decision.codigo_soat_final,
            honorario_code=decision.codigo_honorario_final,
            grupo=decision.grupo_quirurgico,
            original_indexes=[idx for idx, _ in bloque_original],
            current_indexes=sorted(current_indexes),
            recovered_lines=recovered_lines,
            synthetic_needed=synthetic_needed,
            score_debug=score_debug,
            warnings=warnings,
        )

    def reconstruir(
        self,
        glosa,
        decision: Decision2108,
        bloque: Bloque2108Detectado,
        todas_filas_f2_actual: list[list[str]],
        año: str,
    ) -> tuple[list[list[str]], list[list[str]]]:
        datos_honorario = dict(decision.datos_honorario or {})
        if not datos_honorario:
            datos_honorario = {
                "codigo_soat": decision.codigo_soat_final,
                "codigo_honorario": decision.codigo_honorario_final,
                "grupo_quirurgico": decision.grupo_quirurgico or "00",
                "descripcion": decision.codigo_soat_final,
            }
        if decision.codigo_honorario_final:
            datos_honorario["codigo_honorario"] = decision.codigo_honorario_final
        if decision.datos_tarifa:
            datos_honorario["_tarifa_cache"] = decision.datos_tarifa
        elif decision.codigo_honorario_final:
            datos_honorario["_tarifa_cache"] = obtener_tarifa(decision.codigo_honorario_final, año)

        consecutivo_ini = self._max_consecutivo_factura(todas_filas_f2_actual, glosa.factura) + 1
        nuevas_lineas = organizar_bloques_originales(
            glosa.factura,
            decision.codigo_soat_final,
            bloque.recovered_lines,
            datos_honorario,
            consecutivo_ini,
            codigo_reemplazar=decision.codigo_reemplazar_final,
            buscar_renombre_fn=buscar_renombre,
            log_fn=lambda msg: self.log(msg),
        )

        if not self._bloques_cerrados_y_validos(nuevas_lineas, decision):
            decision.requiere_revision_manual = True
            decision.reglas_aplicadas.append("BLOQUE_NO_CERRADO")
            return [], todas_filas_f2_actual

        codigos_borrar = {code for code in {decision.codigo_soat_final, decision.codigo_honorario_final, decision.codigo_reemplazar_final} if code}
        nuevas_filas = reemplazar_lineas_en_furips2(
            todas_filas_f2_actual,
            glosa.factura,
            nuevas_lineas,
            codigos_borrar,
            log_fn=lambda msg: self.log(msg),
            indices_a_borrar=bloque.current_indexes,
        )
        return nuevas_lineas, nuevas_filas

    def validar(
        self,
        glosa,
        decision: Decision2108,
        bloque: Bloque2108Detectado,
        nuevas_lineas: list[list[str]],
        nuevas_filas: list[list[str]],
    ) -> dict:
        factura_lines = [fila for fila in nuevas_filas if get_campo(fila, f2.IDX_FACTURA) == glosa.factura]
        parent_count_nuevo = self._contar_padres_en_bloque(nuevas_lineas, decision.codigo_soat_final)
        honorario_count_nuevo = self._contar_honorarios_en_bloque(nuevas_lineas, decision.codigo_honorario_final)
        bloque_cerrado = self._bloques_cerrados_y_validos(nuevas_lineas, decision)
        parent_exists = any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
            and get_campo(fila, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
            for fila in factura_lines
        )
        honorario_exists = any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
            and self._honorario_corresponde_al_objetivo(fila, decision)
            for fila in factura_lines
        )
        block_contiguous = self._is_block_contiguous(glosa.factura, nuevas_lineas, factura_lines)
        parent_valid = not re.fullmatch(r"39\d{3}", decision.codigo_soat_final or "")
        cardinalidad_ok = parent_count_nuevo >= 1 and parent_count_nuevo == honorario_count_nuevo
        target_match = self._hay_match_objetivo_glosa(nuevas_lineas, glosa, decision)
        old_code_survives = False
        if decision.codigo_reemplazar_final and decision.codigo_reemplazar_final not in {decision.codigo_soat_final, decision.codigo_honorario_final}:
            old_code_survives = any(
                get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_reemplazar_final and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) > 0
                for fila in factura_lines
            )

        economia_ok = self._validar_economia(nuevas_lineas, decision)
        hay_duplicidad = self._hay_duplicidad_logica(nuevas_lineas, decision)
        componentes_huerfanos = self._componentes_huerfanos_mismo_grupo(decision, nuevas_lineas, factura_lines)
        evidencia_fuerte = self._evidencia_total_fuerte(decision, bloque, glosa, factura_lines, nuevas_lineas)

        justificaciones = []
        if parent_exists:
            justificaciones.append(f"padre SOAT {decision.codigo_soat_final} presente en cero")
        if honorario_exists:
            justificaciones.append(f"honorario cirujano {decision.codigo_honorario_final} presente")
        if block_contiguous:
            justificaciones.append("bloque reconstruido contiguo")
        if economia_ok:
            justificaciones.append("economía del bloque coherente")
        if cardinalidad_ok:
            justificaciones.append(f"cardinalidad {parent_count_nuevo} padre(s) / {honorario_count_nuevo} honorario(s) validada")
        if bloque_cerrado:
            justificaciones.append("bloque cerrado padre->cirujano")
        if target_match:
            justificaciones.append("subsanación alineada al valor objetivo de la glosa")
        if componentes_huerfanos:
            justificaciones.append("quedaron componentes del mismo grupo fuera del bloque: " + ", ".join(componentes_huerfanos))

        if not parent_valid:
            justificaciones.append("el padre identificado no es válido para reconstrucción automática")
            return {
                "estado_detallado": "NO_SUBSANABLE_AUTOMATICO",
                "justificacion": "; ".join(justificaciones),
            }

        if self._codigo_padre_es_componente(decision.codigo_soat_final):
            justificaciones.append("el supuesto padre corresponde a un componente y no debe entrar al writer quirúrgico")
            return {
                "estado_detallado": "NO_SUBSANABLE_AUTOMATICO",
                "justificacion": "; ".join(justificaciones),
            }

        estado_detallado = "NO_SUBSANADO"
        validacion_fuerte = (
            parent_exists and honorario_exists and block_contiguous and cardinalidad_ok
            and bloque_cerrado and target_match and not old_code_survives and economia_ok
            and not hay_duplicidad and not componentes_huerfanos
        )
        if validacion_fuerte:
            if bloque.synthetic_needed or decision.requiere_linea_sintetica:
                if evidencia_fuerte:
                    estado_detallado = "SUBSANADO_FIRME"
                elif "USAR_HONORARIO_NORMATIVO_BD" in decision.reglas_aplicadas:
                    estado_detallado = "NO_SUBSANABLE_AUTOMATICO"
                    justificaciones.append("el cirujano solo pudo inferirse por BD y línea sintética sin evidencia fuerte")
                else:
                    estado_detallado = "SUBSANADO_DEBIL"
            elif decision.requiere_revision_manual and not evidencia_fuerte:
                estado_detallado = "REQUIERE_REVISION"
            elif decision.confianza_final == "baja" and not evidencia_fuerte:
                estado_detallado = "REQUIERE_REVISION"
            elif decision.confianza_final == "media" and not evidencia_fuerte:
                estado_detallado = "SUBSANADO_DEBIL"
            else:
                estado_detallado = "SUBSANADO_FIRME"
        elif parent_exists and honorario_exists:
            estado_detallado = "REQUIERE_REVISION"

        if estado_detallado == "REQUIERE_REVISION":
            res_ia = auditar_resultado_final(
                glosa.descripcion,
                [fila for fila in bloque.recovered_lines],
                nuevas_lineas,
                expected_parent=decision.codigo_soat_final,
                expected_honorario=decision.codigo_honorario_final,
            )
            if res_ia.get("estado") == "NO SUBSANADO":
                estado_detallado = "NO_SUBSANABLE_AUTOMATICO" if decision.tipo_caso == "FISICO_CONTRADICE_RECONSTRUCCION" else "NO_SUBSANADO"
                justificaciones.append(f"auditoría IA rechaza el bloque: {res_ia.get('justificacion', '')}")
            else:
                justificaciones.append(f"auditoría IA: {res_ia.get('justificacion', '')}")
                if validacion_fuerte and evidencia_fuerte:
                    estado_detallado = "SUBSANADO_FIRME"
                elif validacion_fuerte:
                    estado_detallado = "SUBSANADO_DEBIL"

        if not justificaciones:
            justificaciones.append("la validación determinística no encontró evidencia suficiente para subsanar el bloque")

        return {
            "estado_detallado": estado_detallado,
            "justificacion": "; ".join(justificaciones),
        }

    def _componentes_huerfanos_mismo_grupo(
        self,
        decision: Decision2108,
        nuevas_lineas: list[list[str]],
        factura_lines: list[list[str]],
    ) -> list[str]:
        if not decision.grupo_quirurgico or not nuevas_lineas or not factura_lines:
            return []

        firmas_bloque = {self._line_signature(fila) for fila in nuevas_lineas}
        group_codes = obtener_codigos_grupo(decision.grupo_quirurgico)
        hallados: list[str] = []
        valor_cirujano = max(
            [
                self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
                for fila in nuevas_lineas
                if get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
                and "HONORARIOS CIRUJANO" in get_campo(fila, f2.IDX_DESCRIPCION).upper()
            ] or [0]
        )
        umbral_significativo = max(1000, int(valor_cirujano * 0.03))

        for fila in factura_lines:
            if self._line_signature(fila) in firmas_bloque:
                continue
            if self._es_linea_ya_reconstruida_para_padre(fila, decision):
                continue
            if self._es_linea_de_otro_bloque(fila, decision):
                continue
            if self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) <= 0:
                continue

            rol = self._inferir_rol_linea(fila, decision)
            if rol not in {"ane", "ayu", "sal", "mat"}:
                continue
            if self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) < umbral_significativo:
                continue
            if not self._linea_apunta_al_grupo(fila, decision, group_codes):
                continue

            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            descripcion = get_campo(fila, f2.IDX_DESCRIPCION).strip()
            hallados.append(codigo or descripcion or rol)

        return hallados

    def _filas_factura_indexadas(self, filas: list[list[str]], factura: str) -> list[tuple[int, list[str]]]:
        factura_norm = str(factura).strip()
        return [(idx, fila) for idx, fila in enumerate(filas) if get_campo(fila, f2.IDX_FACTURA) == factura_norm]

    def _buscar_valor_codigo(self, lineas: list[tuple[int, list[str]]], codigo: str) -> int:
        for _, fila in lineas:
            if get_campo(fila, f2.IDX_CODIGO).strip() == codigo:
                return self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
        return 0

    def _score_line(
        self,
        fila: list[str],
        idx: int,
        anchors: list[int],
        direct_codes: set[str],
        group_codes: set[str],
        decision: Decision2108,
    ) -> tuple[int, list[str]]:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        score = 0
        reasons: list[str] = []

        if codigo in direct_codes:
            score += 5
            reasons.append("codigo_directo")
        if decision.codigo_honorario_final and codigo == decision.codigo_honorario_final and "HONORARIOS CIRUJANO" in descripcion:
            score += 5
            reasons.append("honorario_cirujano")
        renombre = buscar_renombre(codigo)
        if renombre and renombre.get("tipo") in {"esp", "ane", "ayu", "sal", "mat"}:
            score += 4
            reasons.append(f"renombre_{renombre.get('tipo')}")
        if codigo in group_codes:
            score += 3
            reasons.append("grupo_quirurgico")
        if anchors and min(abs(idx - anchor) for anchor in anchors) <= 8:
            score += 1
            reasons.append("cercania_anchor")

        if decision.datos_tarifa and renombre and renombre.get("tipo") in {"esp", "ane", "ayu", "sal", "mat"}:
            prefijo = {
                "esp": "especialista",
                "ane": "anestesiologia",
                "ayu": "ayudantia",
                "sal": "derechos_sala",
                "mat": "materiales",
            }.get(renombre.get("tipo"), "especialista")
            pct, _ = detectar_porcentaje(self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)), decision.datos_tarifa, prefijo=prefijo)
            if pct in {50, 75, 100}:
                score += 2
                reasons.append(f"porcentaje_{pct}")

        return score, reasons

    def _seleccionar_bloque_principal(
        self,
        glosa,
        decision: Decision2108,
        candidatas: list[tuple[int, list[str]]],
    ) -> list[tuple[int, list[str]]]:
        if not candidatas:
            return []

        especialistas = [
            (idx, fila) for idx, fila in candidatas
            if self._es_candidato_especialista(fila, decision)
        ]
        especialistas_compatibles = [
            (idx, fila) for idx, fila in especialistas
            if self._codigo_es_compatible_con_objetivo(glosa, decision, fila)
        ]
        base = especialistas_compatibles or especialistas or candidatas
        primaria = max(base, key=lambda item: self._score_candidato_principal(glosa, decision, item[1]))
        idx_primario = primaria[0]
        pct_primario = self._detectar_porcentaje_rol(primaria[1], "esp", decision)

        seleccion = []
        mejor_especialista_idx = primaria[0]
        mejores_hijos: dict[str, tuple[int, list[str]]] = {}
        group_codes = obtener_codigos_grupo(decision.grupo_quirurgico) if decision.grupo_quirurgico else set()
        for idx, fila in candidatas:
            mismo_grupo = self._linea_apunta_al_grupo(fila, decision, group_codes)
            if abs(idx - idx_primario) > 8 and not mismo_grupo:
                continue
            if self._es_linea_de_otro_bloque(fila, decision):
                continue
            if self._es_candidato_especialista(fila, decision) and idx != mejor_especialista_idx:
                continue
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            rol = self._inferir_rol_linea(fila, decision)
            if rol == "parent":
                continue
            if rol == "misc" and codigo not in {
                decision.codigo_soat_final,
                decision.codigo_honorario_final,
                decision.codigo_reemplazar_final,
                str(glosa.datos_extra.get("codigo_elemento") or "").strip(),
            }:
                continue
            if rol == "esp" and idx != mejor_especialista_idx:
                continue
            if rol == "esp" and especialistas_compatibles and not self._codigo_es_compatible_con_objetivo(glosa, decision, fila):
                continue
            if rol in {"ane", "ayu", "sal", "mat"}:
                if pct_primario is not None:
                    pct_hijo = self._detectar_porcentaje_rol(fila, rol, decision)
                    if pct_hijo != pct_primario and not self._componente_asignable_por_grupo(
                        fila,
                        decision,
                        candidatas,
                        group_codes,
                    ):
                        continue
                previo = mejores_hijos.get(rol)
                if previo is None or abs(idx - idx_primario) < abs(previo[0] - idx_primario):
                    mejores_hijos[rol] = (idx, fila)
                continue
            seleccion.append((idx, fila))

        seleccion.extend(mejores_hijos.values())

        if primaria not in seleccion:
            seleccion.insert(0, primaria)

        seleccion.sort(key=lambda item: item[0])
        return seleccion

    def _linea_apunta_al_grupo(
        self,
        fila: list[str],
        decision: Decision2108,
        group_codes: Optional[set[str]] = None,
    ) -> bool:
        if not decision.grupo_quirurgico:
            return False
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        grupo_objetivo = str(decision.grupo_quirurgico).strip().zfill(2)
        grupos_desc = self._grupos_en_descripcion(descripcion)
        if grupos_desc and grupo_objetivo in grupos_desc:
            return True
        group_codes = group_codes if group_codes is not None else obtener_codigos_grupo(decision.grupo_quirurgico)
        return codigo in group_codes

    def _componente_asignable_por_grupo(
        self,
        fila: list[str],
        decision: Decision2108,
        candidatas: list[tuple[int, list[str]]],
        group_codes: Optional[set[str]] = None,
    ) -> bool:
        if not self._linea_apunta_al_grupo(fila, decision, group_codes):
            return False

        grupos_referencia = self._grupos_en_descripcion(get_campo(fila, f2.IDX_DESCRIPCION))
        if not grupos_referencia:
            grupos_referencia = {str(decision.grupo_quirurgico).strip().zfill(2)} if decision.grupo_quirurgico else set()
        if not grupos_referencia:
            return False

        codigos_compatibles: set[str] = set()
        for grupo in grupos_referencia:
            codigos_compatibles.update(obtener_codigos_grupo(grupo))

        candidatos_procedimiento: set[str] = set()
        for _, candidata in candidatas:
            codigo = get_campo(candidata, f2.IDX_CODIGO).strip()
            if not codigo or codigo in COMPONENT_PARENT_CODES or re.fullmatch(r"39\d{3}", codigo):
                continue
            if self._safe_int(get_campo(candidata, f2.IDX_VLR_TOTAL)) <= 0:
                continue
            if codigo in codigos_compatibles:
                candidatos_procedimiento.add(codigo)

        return len(candidatos_procedimiento) == 1

    def _complementar_desde_original(
        self,
        decision: Decision2108,
        recovered_lines: list[list[str]],
        candidatas_originales: list[tuple[int, list[str]]],
    ) -> list[tuple[int, list[str]]]:
        if not candidatas_originales:
            return []

        roles_presentes = {
            self._inferir_rol_linea(fila, decision)
            for fila in recovered_lines
        }
        complementos = []
        for item in candidatas_originales:
            rol = self._inferir_rol_linea(item[1], decision)
            if rol in {"ane", "ayu", "sal", "mat"} and rol not in roles_presentes:
                complementos.append(item)
                roles_presentes.add(rol)
        return complementos

    def _score_candidato_principal(self, glosa, decision: Decision2108, fila: list[str]) -> int:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper()
        valor = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
        score = 0

        consecutivo_item = glosa.datos_extra.get("consecutivo_item")
        if consecutivo_item is not None:
            try:
                if int(float(get_campo(fila, f2.IDX_CONSECUTIVO) or 0)) == int(consecutivo_item):
                    score += 100
            except Exception:
                pass

        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        valor_glosado = self._safe_int(glosa.datos_extra.get("valor_glosado"))
        valor_reclamado = self._safe_int(glosa.datos_extra.get("valor_reclamado"))

        if codigo and codigo == codigo_excel:
            score += 60
        if codigo and codigo == decision.codigo_reemplazar_final:
            score += 50
        if codigo and codigo == decision.codigo_soat_final and valor > 0:
            score += 40
        if codigo and codigo == decision.codigo_honorario_final:
            score += 35
        if self._es_candidato_especialista(fila, decision):
            score += 40
        if self._codigo_es_compatible_con_objetivo(glosa, decision, fila):
            score += 25
        elif self._es_candidato_especialista(fila, decision):
            score -= 30
        if valor_glosado and valor == valor_glosado:
            score += 45
        elif valor_glosado and abs(valor - valor_glosado) <= max(1, int(valor_glosado * 0.08)):
            score += 20
        if valor_reclamado and valor == valor_reclamado:
            score += 15
        if codigo_excel and codigo_excel in descripcion:
            score += 10
        if decision.codigo_soat_final and decision.codigo_soat_final in descripcion:
            score += 8
        return score

    def _detectar_porcentaje_rol(self, fila: list[str], rol: str, decision: Decision2108) -> Optional[int]:
        if not decision.datos_tarifa:
            return None
        prefijo = {
            "esp": "especialista",
            "ane": "anestesiologia",
            "ayu": "ayudantia",
            "sal": "derechos_sala",
            "mat": "materiales",
        }.get(rol)
        if not prefijo:
            return None
        try:
            porcentaje, _ = detectar_porcentaje(
                self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)),
                decision.datos_tarifa,
                prefijo=prefijo,
            )
        except Exception:
            return None
        return porcentaje if porcentaje in {50, 75, 100} else None

    def _es_candidato_especialista(self, fila: list[str], decision: Decision2108) -> bool:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        if self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) <= 0:
            return False
        if (codigo == decision.codigo_honorario_final and self._honorario_corresponde_al_objetivo(fila, decision)) or self._descripcion_honorario_compatible(descripcion, decision):
            return True
        if codigo in {decision.codigo_soat_final, decision.codigo_reemplazar_final}:
            return True
        renombre = buscar_renombre(codigo)
        return bool(renombre and renombre.get("tipo") == "esp")

    def _codigo_es_compatible_con_objetivo(self, glosa, decision: Decision2108, fila_o_codigo) -> bool:
        if isinstance(fila_o_codigo, list):
            codigo_norm = get_campo(fila_o_codigo, f2.IDX_CODIGO).strip()
            descripcion = get_campo(fila_o_codigo, f2.IDX_DESCRIPCION)
        else:
            codigo_norm = str(fila_o_codigo or "").strip()
            descripcion = ""
        if not codigo_norm:
            return False
        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        if codigo_norm in {codigo_excel, decision.codigo_soat_final, decision.codigo_reemplazar_final}:
            return True
        if codigo_norm == decision.codigo_honorario_final:
            return self._honorario_corresponde_al_objetivo_desde_texto(codigo_norm, descripcion, decision)
        return False

    def _inferir_rol_linea(self, fila: list[str], decision: Decision2108) -> str:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        if codigo == decision.codigo_soat_final and get_campo(fila, f2.IDX_TIPO).strip() == "2" and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0:
            return "parent"
        if (codigo == decision.codigo_honorario_final and self._honorario_corresponde_al_objetivo(fila, decision)) or self._descripcion_honorario_compatible(descripcion, decision):
            return "esp"
        renombre = buscar_renombre(codigo)
        if renombre:
            tipo = str(renombre.get("tipo") or "").strip()
            if tipo in {"esp", "ane", "ayu", "sal", "mat"}:
                return tipo
        return "misc"

    def _is_direct_parent_or_honorario(self, fila: list[str], decision: Decision2108) -> bool:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        if codigo == decision.codigo_soat_final and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0:
            return True
        if codigo == decision.codigo_honorario_final and self._honorario_corresponde_al_objetivo(fila, decision):
            return True
        return False

    def _max_consecutivo_factura(self, filas: list[list[str]], factura: str) -> int:
        maximo = 0
        for fila in filas:
            if get_campo(fila, f2.IDX_FACTURA) != str(factura).strip():
                continue
            try:
                maximo = max(maximo, int(float(get_campo(fila, f2.IDX_CONSECUTIVO) or 0)))
            except Exception:
                pass
        return maximo

    def _line_signature(self, fila: list[str]) -> tuple[str, ...]:
        return tuple(str(valor or "") for valor in fila)

    def _safe_int(self, value: Any) -> int:
        try:
            return int(float(str(value or 0)))
        except Exception:
            return 0

    def _is_block_contiguous(self, factura: str, nuevas_lineas: list[list[str]], factura_lines: list[list[str]]) -> bool:
        if not nuevas_lineas:
            return False
        signatures = [self._line_signature(fila) for fila in factura_lines]
        target = [self._line_signature(fila) for fila in nuevas_lineas]
        target_len = len(target)
        for pos in range(0, len(signatures) - target_len + 1):
            if signatures[pos: pos + target_len] == target:
                return True
        return False

    def _validar_economia(self, nuevas_lineas: list[list[str]], decision: Decision2108) -> bool:
        if not nuevas_lineas:
            return False
        if not decision.datos_tarifa or not decision.codigo_honorario_final:
            return True

        for fila in nuevas_lineas:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper()
            if codigo == decision.codigo_honorario_final and "HONORARIOS CIRUJANO" in descripcion:
                pct, _ = detectar_porcentaje(self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)), decision.datos_tarifa, prefijo="especialista")
                return pct in {50, 75, 100}
        return True

    def _resultado_bloqueado(self, estado: str, justificacion: str, decision: Decision2108) -> dict:
        return {
            "estado_detallado": estado,
            "justificacion": justificacion,
        }

    def _codigo_padre_es_componente(self, codigo: str) -> bool:
        codigo_norm = str(codigo or "").strip()
        return not codigo_norm or codigo_norm in COMPONENT_PARENT_CODES or re.fullmatch(r"39\d{3}", codigo_norm) is not None

    def _codigo_padre_valido(self, codigo: str) -> bool:
        codigo_norm = str(codigo or "").strip()
        if not re.fullmatch(r"\d{4,5}", codigo_norm):
            return False
        return not self._codigo_padre_es_componente(codigo_norm)

    def _codigos_en_descripcion(self, descripcion: str) -> set[str]:
        return set(re.findall(r"\b\d{4,5}\b", str(descripcion or "").upper()))

    def _grupos_en_descripcion(self, descripcion: str) -> set[str]:
        descripcion_norm = str(descripcion or "").upper()
        if "GRUPO" not in descripcion_norm:
            return set()
        return {
            match.zfill(2)
            for match in re.findall(r"\b(\d{1,2})\b", descripcion_norm)
        }

    def _es_linea_ya_reconstruida_para_padre(self, fila: list[str], decision: Decision2108) -> bool:
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        padre = str(decision.codigo_soat_final or "").strip()
        if not descripcion or not padre:
            return False
        if not descripcion.startswith(f"{padre} "):
            return False
        if codigo == decision.codigo_honorario_final and "HONORARIOS CIRUJANO" in descripcion:
            return True
        return any(token in descripcion for token in [
            "HONORARIOS ANESTESIA",
            "HONORARIOS AYUDANTIA",
            "DERECHOS DE SALA",
            "MATERIALES",
        ])

    def _descripcion_honorario_compatible(self, descripcion: str, decision: Decision2108) -> bool:
        descripcion_norm = str(descripcion or "").upper().strip()
        if "HONORARIOS CIRUJANO" not in descripcion_norm:
            return False
        codigos_desc = self._codigos_en_descripcion(descripcion_norm)
        padres_desc = {codigo for codigo in codigos_desc if not re.fullmatch(r"39\d{3}", codigo)}
        if not padres_desc:
            return True
        return str(decision.codigo_soat_final or "").strip() in padres_desc

    def _honorario_corresponde_al_objetivo_desde_texto(self, codigo: str, descripcion: str, decision: Decision2108) -> bool:
        if str(codigo or "").strip() != str(decision.codigo_honorario_final or "").strip():
            return False
        if not self._codigo_es_cirujano_valido(codigo, decision):
            return False
        descripcion_norm = str(descripcion or "").upper().strip()
        if not descripcion_norm:
            return True
        return self._descripcion_honorario_compatible(descripcion_norm, decision)

    def _codigo_es_cirujano_valido(self, codigo: str, decision: Decision2108) -> bool:
        codigo_norm = str(codigo or "").strip()
        if not re.fullmatch(r"39\d{3}", codigo_norm):
            return False
        codigo_bd = str(
            (decision.datos_honorario or {}).get("codigo_honorario")
            or (decision.datos_honorario or {}).get("codigo_cirujano")
            or ""
        ).strip()
        if codigo_bd and codigo_norm == codigo_bd:
            return True
        renombre = buscar_renombre(codigo_norm)
        return bool(renombre and str(renombre.get("tipo") or "").strip() == "esp")

    def _honorario_corresponde_al_objetivo(self, fila: list[str], decision: Decision2108) -> bool:
        return self._honorario_corresponde_al_objetivo_desde_texto(
            get_campo(fila, f2.IDX_CODIGO).strip(),
            get_campo(fila, f2.IDX_DESCRIPCION),
            decision,
        )

    def _tiene_evidencia_fuerte(
        self,
        decision: Decision2108,
        codigo_excel: str,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
    ) -> bool:
        codigos_original = {get_campo(fila, f2.IDX_CODIGO).strip() for _, fila in lineas_original}
        codigos_actual = {get_campo(fila, f2.IDX_CODIGO).strip() for _, fila in lineas_actual}
        parent_source = str(decision.fuente_padre or "").strip().lower()
        honor_source = str(decision.fuente_honorario or "").strip().lower()
        parent_anchor = decision.codigo_soat_final in codigos_original or decision.codigo_soat_final in codigos_actual or decision.codigo_soat_final == codigo_excel
        honor_anchor = not decision.codigo_honorario_final or decision.codigo_honorario_final in codigos_original or decision.codigo_honorario_final in codigos_actual
        return (parent_source in STRONG_SOURCES or parent_anchor) and (honor_source in STRONG_SOURCES or honor_anchor)

    def _resolver_current_indexes_bloque(
        self,
        decision: Decision2108,
        lineas_actual: list[tuple[int, list[str]]],
        bloque_actual: list[tuple[int, list[str]]],
        recovered_lines: list[list[str]],
    ) -> set[int]:
        current_indexes = {idx for idx, _ in bloque_actual}
        if not recovered_lines:
            return current_indexes

        anchor_idx = bloque_actual[0][0] if bloque_actual else None
        roles_cubiertos = {
            self._inferir_rol_linea(fila, decision)
            for _, fila in bloque_actual
        }

        for fila in recovered_lines:
            rol = self._inferir_rol_linea(fila, decision)
            if rol not in {"ane", "ayu", "sal", "mat"} or rol in roles_cubiertos:
                continue
            idx_match = self._buscar_indice_actual_para_complemento(
                lineas_actual,
                decision,
                fila,
                current_indexes,
                anchor_idx,
            )
            if idx_match is not None:
                current_indexes.add(idx_match)
                roles_cubiertos.add(rol)

        return current_indexes

    def _buscar_indice_actual_para_complemento(
        self,
        lineas_actual: list[tuple[int, list[str]]],
        decision: Decision2108,
        fila_objetivo: list[str],
        usados: set[int],
        anchor_idx: Optional[int],
    ) -> Optional[int]:
        rol_objetivo = self._inferir_rol_linea(fila_objetivo, decision)
        valor_objetivo = self._safe_int(get_campo(fila_objetivo, f2.IDX_VLR_TOTAL))
        codigo_objetivo = get_campo(fila_objetivo, f2.IDX_CODIGO).strip()
        mejor: Optional[tuple[tuple[int, int], int]] = None

        for idx, fila in lineas_actual:
            if idx in usados:
                continue
            if self._es_linea_ya_reconstruida_para_padre(fila, decision):
                continue
            if self._inferir_rol_linea(fila, decision) != rol_objetivo:
                continue
            if self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) != valor_objetivo:
                continue

            clave = (
                abs(idx - anchor_idx) if anchor_idx is not None else 0,
                0 if get_campo(fila, f2.IDX_CODIGO).strip() == codigo_objetivo else 1,
            )
            if mejor is None or clave < mejor[0]:
                mejor = (clave, idx)

        return mejor[1] if mejor else None

    def _tiene_ancla_fuerte(
        self,
        decision: Decision2108,
        glosa,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
    ) -> bool:
        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        if codigo_excel and codigo_excel == str(decision.codigo_soat_final or "").strip() and self._codigo_padre_valido(codigo_excel):
            return True
        return self._tiene_evidencia_fuerte(decision, codigo_excel, lineas_original, lineas_actual)

    def _buscar_padres_compatibles(
        self,
        grupo_quirurgico: str,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
    ) -> set[str]:
        if not grupo_quirurgico:
            return set()
        candidatos = set()
        for _, fila in lineas_original + lineas_actual:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            if self._codigo_padre_es_componente(codigo):
                continue
            datos = obtener_datos_honorario(codigo) or {}
            if str(datos.get("grupo_quirurgico") or "").strip() == str(grupo_quirurgico).strip():
                candidatos.add(codigo)
        return candidatos

    def _fisico_contradice_reconstruccion(self, decision: Decision2108, texto_enriquecido: str) -> bool:
        texto = str(texto_enriquecido or "").upper()
        if "FACTURA FÍSICA" not in texto:
            return False
        patrones_negativos = [
            "NO REGISTRA", "NO SE EVIDENCIA", "NO EVIDENCIA", "NO PRESENTA",
            "NO SOPORTA", "NO CORRESPONDE", "NO APARECE", "NO EXISTE",
        ]
        if not any(patron in texto for patron in patrones_negativos):
            return False
        if decision.codigo_soat_final and decision.codigo_soat_final in texto:
            return False
        if decision.evidencia_padre and decision.codigo_soat_final and decision.codigo_soat_final in decision.evidencia_padre:
            return False
        return True

    def _es_linea_de_otro_bloque(self, fila: list[str], decision: Decision2108) -> bool:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper()
        if codigo == decision.codigo_soat_final:
            return False
        if codigo == decision.codigo_honorario_final:
            return not self._honorario_corresponde_al_objetivo(fila, decision)
        if get_campo(fila, f2.IDX_TIPO).strip() == "2" and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0:
            return True
        if "HONORARIOS CIRUJANO" in descripcion:
            codigos_desc = self._codigos_en_descripcion(descripcion)
            codigos_desc.discard(decision.codigo_soat_final)
            if codigos_desc:
                return True
        if decision.grupo_quirurgico and "GRUPO" in descripcion:
            grupos_desc = self._grupos_en_descripcion(descripcion)
            if grupos_desc and str(decision.grupo_quirurgico).strip().zfill(2) not in grupos_desc:
                return True
        return False

    def _contar_padres_en_bloque(self, lineas: list[list[str]], codigo_soat: str) -> int:
        return sum(
            1 for fila in lineas
            if get_campo(fila, f2.IDX_CODIGO).strip() == codigo_soat
            and get_campo(fila, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
        )

    def _contar_honorarios_en_bloque(self, lineas: list[list[str]], codigo_honorario: str) -> int:
        return sum(
            1 for fila in lineas
            if get_campo(fila, f2.IDX_CODIGO).strip() == codigo_honorario
            and "HONORARIOS CIRUJANO" in get_campo(fila, f2.IDX_DESCRIPCION).upper()
        )

    def _bloque_unico_y_cerrado(self, nuevas_lineas: list[list[str]], decision: Decision2108) -> bool:
        if not nuevas_lineas:
            return False
        if self._contar_padres_en_bloque(nuevas_lineas, decision.codigo_soat_final) != 1:
            return False
        if self._contar_honorarios_en_bloque(nuevas_lineas, decision.codigo_honorario_final) != 1:
            return False
        if len(nuevas_lineas) < 2:
            return False
        primera = nuevas_lineas[0]
        segunda = nuevas_lineas[1]
        return (
            get_campo(primera, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
            and get_campo(primera, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(primera, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(primera, f2.IDX_VLR_TOTAL)) == 0
            and get_campo(segunda, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
            and "HONORARIOS CIRUJANO" in get_campo(segunda, f2.IDX_DESCRIPCION).upper()
        )

    def _bloques_cerrados_y_validos(self, nuevas_lineas: list[list[str]], decision: Decision2108) -> bool:
        if not nuevas_lineas:
            return False
        idx = 0
        bloques = 0
        while idx < len(nuevas_lineas):
            fila = nuevas_lineas[idx]
            es_padre = (
                get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
                and get_campo(fila, f2.IDX_TIPO).strip() == "2"
                and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
                and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
            )
            if not es_padre:
                return False
            if idx + 1 >= len(nuevas_lineas):
                return False
            siguiente = nuevas_lineas[idx + 1]
            es_cirujano = (
                get_campo(siguiente, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
                and "HONORARIOS CIRUJANO" in get_campo(siguiente, f2.IDX_DESCRIPCION).upper()
            )
            if not es_cirujano:
                return False
            bloques += 1
            idx += 2
            while idx < len(nuevas_lineas):
                fila_siguiente = nuevas_lineas[idx]
                if (
                    get_campo(fila_siguiente, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
                    and get_campo(fila_siguiente, f2.IDX_TIPO).strip() == "2"
                    and self._safe_int(get_campo(fila_siguiente, f2.IDX_CANTIDAD)) == 0
                    and self._safe_int(get_campo(fila_siguiente, f2.IDX_VLR_TOTAL)) == 0
                ):
                    break
                idx += 1
        return bloques >= 1

    def _hay_duplicidad_logica(self, nuevas_lineas: list[list[str]], decision: Decision2108) -> bool:
        if not nuevas_lineas:
            return False
        firmas = []
        idx = 0
        while idx < len(nuevas_lineas) - 1:
            fila = nuevas_lineas[idx]
            siguiente = nuevas_lineas[idx + 1]
            es_padre = (
                get_campo(fila, f2.IDX_TIPO).strip() == "2"
                and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
                and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
            )
            es_cirujano = "HONORARIOS CIRUJANO" in get_campo(siguiente, f2.IDX_DESCRIPCION).upper()
            if es_padre and es_cirujano:
                firmas.append((
                    get_campo(fila, f2.IDX_CODIGO).strip(),
                    get_campo(siguiente, f2.IDX_CODIGO).strip(),
                    self._safe_int(get_campo(siguiente, f2.IDX_VLR_TOTAL)),
                ))
            idx += 1
        return len(firmas) != len(set(firmas))

    def _hay_match_objetivo_glosa(self, nuevas_lineas: list[list[str]], glosa, decision: Decision2108) -> bool:
        valor_objetivo = self._safe_int(glosa.datos_extra.get("valor_glosado")) or self._safe_int(glosa.datos_extra.get("valor_reclamado"))
        if valor_objetivo <= 0:
            return True
        tolerancia = max(1, int(valor_objetivo * 0.08))
        for fila in nuevas_lineas:
            if get_campo(fila, f2.IDX_CODIGO).strip() != decision.codigo_honorario_final:
                continue
            if "HONORARIOS CIRUJANO" not in get_campo(fila, f2.IDX_DESCRIPCION).upper():
                continue
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if abs(valor - valor_objetivo) <= tolerancia:
                return True
        return False

    def _evidencia_total_fuerte(
        self,
        decision: Decision2108,
        bloque: Bloque2108Detectado,
        glosa,
        factura_lines: list[list[str]],
        nuevas_lineas: list[list[str]],
    ) -> bool:
        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        parent_fuerte = decision.fuente_padre in STRONG_SOURCES or decision.codigo_soat_final == codigo_excel
        honorario_fuerte = decision.fuente_honorario in STRONG_SOURCES or bool(decision.datos_honorario.get("codigo_honorario"))
        sin_conflictos = not self._hay_duplicidad_logica(nuevas_lineas, decision) and self._bloque_unico_y_cerrado(nuevas_lineas, decision)
        sin_sobrevivientes = not any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_reemplazar_final
            and decision.codigo_reemplazar_final not in {decision.codigo_soat_final, decision.codigo_honorario_final}
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) > 0
            for fila in factura_lines
        )
        warnings_relevantes = [
            warning for warning in bloque.warnings
            if "reconstrucción controlada" not in warning.lower()
        ]
        return parent_fuerte and honorario_fuerte and sin_conflictos and sin_sobrevivientes and not warnings_relevantes