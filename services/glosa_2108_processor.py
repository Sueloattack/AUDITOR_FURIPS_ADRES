from __future__ import annotations

import re
from collections import Counter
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
from services.glosa_2108_procedimientos_rearmador import Decision2108Procedimiento, Rearmador2108Procedimientos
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
class Factura2108Context:
    factura: str
    glosas: list[Any]
    furips_orig: list[tuple[int, list[str]]]
    furips_reac: list[tuple[int, list[str]]]
    texto_fisico: str
    texto_enriquecido: str
    año: str


@dataclass
class ExpectedBlock2108:
    parent_code: str
    grupo: str
    roles_observados: set[str]
    codigos_observados: Dict[str, str]
    evidencia_texto: str
    confianza: str
    porcentaje: int = 100
    valores_esperados: Dict[str, int] = field(default_factory=dict)
    glosas: list[Any] = field(default_factory=list)
    decision: Optional[Decision2108] = None


@dataclass
class ResolvedBlock2108:
    parent_code: str
    honorario_cirujano: str
    grupo: str
    roles_observados: set[str]
    codigos_observados: Dict[str, str]
    porcentaje: int = 100
    valores_esperados: Dict[str, int] = field(default_factory=dict)
    glosas: list[Any] = field(default_factory=list)
    decision: Optional[Decision2108] = None
    ambiguous: bool = False
    ambiguity_reason: str = ""


@dataclass
class ResultadoFactura2108:
    todas_filas_f2: list[list[str]]
    resultados: list[tuple[Any, Resultado2108]] = field(default_factory=list)


class Glosa2108Processor:
    def __init__(self, log_fn: Optional[Callable[[str, str], None]] = None):
        self.log_fn = log_fn
        self.rearmador_procedimientos = Rearmador2108Procedimientos(
            obtener_datos_honorario_fn=obtener_datos_honorario,
            obtener_tarifa_fn=obtener_tarifa,
            buscar_renombre_fn=buscar_renombre,
            detectar_porcentaje_fn=detectar_porcentaje,
            obtener_codigos_grupo_fn=obtener_codigos_grupo,
        )

    def log(self, mensaje: str, nivel: str = "INFO") -> None:
        if self.log_fn:
            self.log_fn(mensaje, nivel)

    def procesar_factura_procedimientos(
        self,
        glosas: list[Any],
        texto_enriquecido: str,
        texto_fisico: str,
        todas_filas_f2_original: list[list[str]],
        todas_filas_f2_actual: list[list[str]],
        año: str,
    ) -> ResultadoFactura2108:
        if not glosas:
            return ResultadoFactura2108(todas_filas_f2=todas_filas_f2_actual, resultados=[])

        factura = str(glosas[0].factura or "").strip()
        ctx = Factura2108Context(
            factura=factura,
            glosas=list(glosas),
            furips_orig=self._filas_factura_indexadas(todas_filas_f2_original, factura),
            furips_reac=self._filas_factura_indexadas(todas_filas_f2_actual, factura),
            texto_fisico=texto_fisico,
            texto_enriquecido=texto_enriquecido,
            año=año,
        )

        baseline_total_reac = self._sumar_total_factura(todas_filas_f2_actual, factura)
        resultados: list[tuple[Any, Resultado2108]] = []
        expected_blocks: list[ExpectedBlock2108] = []
        for glosa in glosas:
            extraccion = self.extraer(glosa, texto_enriquecido)
            decision = self.normalizar(glosa, extraccion, ctx.furips_orig, ctx.furips_reac, año)
            clasificacion = self.clasificar_caso(glosa, decision, ctx.furips_orig, ctx.furips_reac, texto_enriquecido)
            if clasificacion:
                resultados.append((
                    glosa,
                    Resultado2108(
                        todas_filas_f2=todas_filas_f2_actual,
                        estado_detallado=clasificacion["estado_detallado"],
                        justificacion=clasificacion["justificacion"],
                        codigo_soat=decision.codigo_soat_final,
                        codigo_honorario=decision.codigo_honorario_final,
                        codigo_reemplazar=decision.codigo_reemplazar_final,
                        reglas_aplicadas=decision.reglas_aplicadas,
                        requiere_revision_manual=decision.requiere_revision_manual,
                    ),
                ))
                continue
            expected = self._build_expected_block(ctx, glosa, decision)
            if expected is None:
                resultados.append((
                    glosa,
                    Resultado2108(
                        todas_filas_f2=todas_filas_f2_actual,
                        estado_detallado="REQUIERE_REVISION",
                        justificacion="No fue posible construir un bloque esperado firme para la factura.",
                        codigo_soat=decision.codigo_soat_final,
                        codigo_honorario=decision.codigo_honorario_final,
                        codigo_reemplazar=decision.codigo_reemplazar_final,
                        reglas_aplicadas=list(decision.reglas_aplicadas) + ["SIN_EXPECTED_BLOCK"],
                        requiere_revision_manual=True,
                    ),
                ))
                continue
            self._merge_expected_block(expected_blocks, expected, ctx)

        resolved_blocks: list[ResolvedBlock2108] = []
        for expected in expected_blocks:
            resolved = self._resolve_expected_block(ctx, expected)
            if resolved.ambiguous:
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_f2_actual,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=resolved.ambiguity_reason or "Ambiguo entre bloques compatibles.",
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + ["AMBIGUO_ENTRE_BLOQUES"],
                            requiere_revision_manual=True,
                        ),
                    ))
                continue
            resolved_blocks.append(resolved)

        pendientes = {id(glosa): glosa for block in expected_blocks for glosa in block.glosas}
        candidatos = self.rearmador_procedimientos.clasificar_lineas_factura(ctx.furips_reac, resolved_blocks, año)
        used_line_ids: set[int] = set()
        todas_filas_resultado = todas_filas_f2_actual
        planes_aprobados: list[tuple[ResolvedBlock2108, Any]] = []

        for resolved in resolved_blocks:
            protected_codes = self._protected_codes_for_other_blocks(resolved_blocks, resolved)
            cluster = self.rearmador_procedimientos.construir_cluster_para_bloque(
                resolved,
                candidatos,
                used_line_ids,
                año,
                protected_codes=protected_codes,
            )
            if not cluster:
                lineas_factura_actuales = [
                    fila for fila in todas_filas_resultado
                    if get_campo(fila, f2.IDX_FACTURA) == factura
                ]
                rearmado_visible = self.rearmador_procedimientos.rearmar_bloque_visible_escalado(
                    resolved,
                    ctx.furips_reac,
                    lineas_factura_actuales,
                )
                if rearmado_visible.estado == "SUBSANADO_FIRME":
                    indices_actuales = self._remap_invoice_indices(
                        factura,
                        todas_filas_resultado,
                        ctx.furips_reac,
                        rearmado_visible.indices_a_reemplazar,
                    )
                    simuladas = reemplazar_lineas_en_furips2(
                        todas_filas_resultado,
                        factura,
                        rearmado_visible.block_rows,
                        {resolved.parent_code, resolved.honorario_cirujano},
                        log_fn=None,
                        indices_a_borrar=indices_actuales,
                    )
                    total_despues = self._sumar_total_factura(simuladas, factura)
                    if total_despues != baseline_total_reac:
                        rearmado_visible = Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=(
                                "El fallback visible escalado no conserva exactamente la economía de la factura "
                                f"frente al reacondicionado base ({baseline_total_reac} -> {total_despues})."
                            ),
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + ["GUARDARRAIL_ECONOMIA_REAC", "ESCALADO_VISIBLE_ORIGINAL"],
                            requiere_revision_manual=True,
                        )
                    else:
                        factura_lines_simuladas = [
                            fila for fila in simuladas
                            if get_campo(fila, f2.IDX_FACTURA) == factura
                        ]
                        validar_valores_esperados = "ESCALADO_VISIBLE_ORIGINAL" not in rearmado_visible.reglas
                        if self._validar_bloque_final_por_roles(
                            resolved,
                            rearmado_visible.block_rows,
                            factura_lines_simuladas,
                            validar_valores_esperados=validar_valores_esperados,
                        ):
                            todas_filas_resultado = simuladas
                            used_line_ids.update(rearmado_visible.indices_a_reemplazar)
                            planes_aprobados.append((resolved, rearmado_visible))
                            continue
                expected_roles_txt = ", ".join(sorted(set(resolved.roles_observados or {"cirujano"})))
                expected_codes_txt = ", ".join(
                    f"{rol}:{codigo}"
                    for rol, codigo in sorted((resolved.codigos_observados or {}).items())
                    if codigo
                )
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=(
                                "No se encontró un cluster de líneas reales del reacondicionado para el bloque. "
                                f"Roles esperados: {expected_roles_txt or 'N/D'}. "
                                f"Códigos observados: {expected_codes_txt or 'N/D'}."
                            ),
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + ["SIN_CLUSTER_REAC"],
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
                continue

            faltantes = set(resolved.roles_observados or {"cirujano"}) - cluster.roles_presentes()
            if faltantes:
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=f"El bloque quedó incompleto; faltan roles reales del reacondicionado: {', '.join(sorted(faltantes))}.",
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + ["BLOQUE_INCOMPLETO_NO_FIRME"],
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
                continue

            lineas_factura_actuales = [
                fila for fila in todas_filas_resultado
                if get_campo(fila, f2.IDX_FACTURA) == factura
            ]
            rearmado = self.rearmador_procedimientos.rearmar_bloque_desde_cluster(resolved, cluster, lineas_factura_actuales)
            if rearmado.estado != "SUBSANADO_FIRME":
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado=rearmado.estado,
                            justificacion=rearmado.motivo,
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + list(rearmado.reglas),
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
                continue

            indices_actuales = self._remap_invoice_indices(
                factura,
                todas_filas_resultado,
                ctx.furips_reac,
                rearmado.indices_a_reemplazar,
            )
            simuladas = reemplazar_lineas_en_furips2(
                todas_filas_resultado,
                factura,
                rearmado.block_rows,
                {resolved.parent_code, resolved.honorario_cirujano},
                log_fn=None,
                indices_a_borrar=indices_actuales,
            )
            total_despues = self._sumar_total_factura(simuladas, factura)
            if total_despues != baseline_total_reac:
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=(
                                "El plan propuesto no conserva exactamente la economía de la factura "
                                f"frente al reacondicionado base ({baseline_total_reac} -> {total_despues})."
                            ),
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + ["GUARDARRAIL_ECONOMIA_REAC"],
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
                continue

            factura_lines_simuladas = [
                fila for fila in simuladas
                if get_campo(fila, f2.IDX_FACTURA) == factura
            ]
            if not self._validar_bloque_final_por_roles(resolved, rearmado.block_rows, factura_lines_simuladas):
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion="La validación final del bloque rearmado falló antes de comprometer el reemplazo en la factura.",
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=(resolved.decision.reglas_aplicadas if resolved.decision else []) + list(rearmado.reglas) + ["VALIDACION_FINAL_FALLA"],
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
                continue

            todas_filas_resultado = simuladas
            used_line_ids.update(rearmado.indices_a_reemplazar)
            planes_aprobados.append((resolved, rearmado))

        total_final = self._sumar_total_factura(todas_filas_resultado, factura)
        if total_final != baseline_total_reac:
            todas_filas_resultado = todas_filas_f2_actual
            resultados = self._reasignar_snapshot_resultados(resultados, todas_filas_resultado)
            for resolved, rearmado in planes_aprobados:
                reglas = (resolved.decision.reglas_aplicadas if resolved.decision else []) + list(rearmado.reglas) + ["DERIVA_ECONOMICA_FINAL_FACTURA"]
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="REQUIERE_REVISION",
                            justificacion=(
                                "La validación económica final de la factura no coincidió con el reacondicionado base "
                                f"({baseline_total_reac} -> {total_final}); se revierte al snapshot seguro."
                            ),
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=reglas,
                            requiere_revision_manual=True,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)
        else:
            for resolved, rearmado in planes_aprobados:
                reglas = (resolved.decision.reglas_aplicadas if resolved.decision else []) + list(rearmado.reglas)
                for glosa in resolved.glosas:
                    resultados.append((
                        glosa,
                        Resultado2108(
                            todas_filas_f2=todas_filas_resultado,
                            estado_detallado="SUBSANADO_FIRME",
                            justificacion=rearmado.motivo,
                            codigo_soat=resolved.parent_code,
                            codigo_honorario=resolved.honorario_cirujano,
                            codigo_reemplazar=resolved.decision.codigo_reemplazar_final if resolved.decision else "",
                            reglas_aplicadas=reglas,
                            requiere_revision_manual=False,
                        ),
                    ))
                    pendientes.pop(id(glosa), None)

        for glosa in pendientes.values():
            resultados.append((
                glosa,
                Resultado2108(
                    todas_filas_f2=todas_filas_resultado,
                    estado_detallado="REQUIERE_REVISION",
                    justificacion="La factura no pudo asignarse a un bloque de procedimientos firme en el nuevo flujo por factura.",
                    codigo_soat="",
                    codigo_honorario="",
                    codigo_reemplazar="",
                    reglas_aplicadas=["SIN_ASIGNACION_BLOQUE_FACTURA"],
                    requiere_revision_manual=True,
                ),
            ))

        resultados.sort(key=lambda item: item[0].fila_excel)
        return ResultadoFactura2108(todas_filas_f2=todas_filas_resultado, resultados=resultados)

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
        if self._es_glosa_procedimiento(glosa):
            return self._procesar_rearmado_procedimiento(glosa, decision, bloque, todas_filas_f2_actual, año)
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

        if codigo_excel and not re.fullmatch(r"39\d{3}", codigo_excel):
            if self._es_glosa_procedimiento(glosa):
                if decision.codigo_soat_final != codigo_excel:
                    decision.codigo_soat_final = codigo_excel
                    decision.fuente_padre = "excel"
                    decision.evidencia_padre = f"Código objetivo del Excel para el procedimiento: {codigo_excel}"
                    decision.reglas_aplicadas.append("PRIORIZAR_CODIGO_EXCEL_PROCEDIMIENTO")
            elif codigo_excel in codigos_factura and (not decision.codigo_soat_final or decision.codigo_soat_final not in codigos_factura):
                decision.codigo_soat_final = codigo_excel
                decision.fuente_padre = "excel"
                decision.evidencia_padre = f"Código del Excel presente en factura: {codigo_excel}"
                decision.reglas_aplicadas.append("PRESERVAR_CODIGO_EXCEL")
            if not decision.codigo_reemplazar_final:
                decision.codigo_reemplazar_final = codigo_excel

        codigo_fisico_explicito = self._codigo_fisico_explicito_en_glosa(glosa)
        if self._es_glosa_procedimiento(glosa) and codigo_fisico_explicito:
            if decision.codigo_honorario_final != codigo_fisico_explicito:
                decision.codigo_honorario_final = codigo_fisico_explicito
                decision.fuente_honorario = "glosa"
                decision.evidencia_honorario = f"Código físico explícito en la descripción de la glosa: {codigo_fisico_explicito}"
                decision.reglas_aplicadas.append("PRIORIZAR_CODIGO_FISICO_EXPLICITO_GLOSA")

        if (
            self._es_glosa_procedimiento(glosa)
            and codigo_excel
            and not re.fullmatch(r"39\d{3}", codigo_excel)
            and decision.codigo_reemplazar_final
            and decision.codigo_reemplazar_final != codigo_excel
            and not re.fullmatch(r"39\d{3}", decision.codigo_reemplazar_final)
        ):
            decision.codigo_reemplazar_final = codigo_excel
            if "ANCLAR_REEMPLAZO_AL_PADRE_GLOSA" not in decision.reglas_aplicadas:
                decision.reglas_aplicadas.append("ANCLAR_REEMPLAZO_AL_PADRE_GLOSA")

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
            honorario_bd = str(datos_honorario.get("codigo_honorario") or "").strip()

            if honorario_bd and not decision.codigo_honorario_final:
                decision.codigo_honorario_final = honorario_bd
                decision.fuente_honorario = "bd"
                decision.evidencia_honorario = f"Honorario normativo BD para SOAT {decision.codigo_soat_final}"
                decision.reglas_aplicadas.append("USAR_HONORARIO_NORMATIVO_BD")
            elif honorario_bd and decision.codigo_honorario_final and decision.codigo_honorario_final != honorario_bd:
                if decision.codigo_honorario_final in codigos_factura:
                    decision.reglas_aplicadas.append("PRIORIZAR_FISICO_SOBRE_MAGNETICO")
                else:
                    decision.codigo_honorario_final = honorario_bd
                    decision.fuente_honorario = "bd"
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

        base_block = self._elegir_bloque_base(decision, bloque_original, bloque_actual)
        recovered_lines = [list(fila) for _, fila in base_block]
        recovered_signatures = {self._line_signature(fila) for _, fila in base_block}

        for _, fila in self._complementar_desde_original(decision, recovered_lines, bloque_original):
            signature = self._line_signature(fila)
            if signature not in recovered_signatures:
                recovered_lines.append(list(fila))
                recovered_signatures.add(signature)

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
            original_indexes=[idx for idx, _ in selected_original],
            current_indexes=[idx for idx, _ in selected_current],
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

        if not self._bloque_unico_y_cerrado(nuevas_lineas, decision):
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
        bloque_cerrado = self._bloque_unico_y_cerrado(nuevas_lineas, decision)
        parent_exists = any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
            and get_campo(fila, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
            for fila in factura_lines
        )
        honorario_exists = any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
            and "HONORARIOS CIRUJANO" in get_campo(fila, f2.IDX_DESCRIPCION).upper()
            for fila in factura_lines
        )
        block_contiguous = self._is_block_contiguous(glosa.factura, nuevas_lineas, factura_lines)
        parent_valid = not re.fullmatch(r"39\d{3}", decision.codigo_soat_final or "")
        cardinalidad_ok = parent_count_nuevo == 1 and honorario_count_nuevo == 1
        old_code_survives = False
        if decision.codigo_reemplazar_final and decision.codigo_reemplazar_final not in {decision.codigo_soat_final, decision.codigo_honorario_final}:
            old_code_survives = any(
                get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_reemplazar_final and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) > 0
                for fila in factura_lines
            )

        economia_ok = self._validar_economia(nuevas_lineas, decision)
        hay_duplicidad = self._hay_duplicidad_logica(nuevas_lineas, decision)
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
            justificaciones.append("cardinalidad 1 padre / 1 honorario validada")
        if bloque_cerrado:
            justificaciones.append("bloque cerrado padre->cirujano")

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
            and bloque_cerrado and not old_code_survives and economia_ok and not hay_duplicidad
        )
        if validacion_fuerte:
            if bloque.synthetic_needed or decision.requiere_linea_sintetica:
                estado_detallado = "SUBSANADO_FIRME" if evidencia_fuerte else "SUBSANADO_DEBIL"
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

    def _es_glosa_procedimiento(self, glosa) -> bool:
        return str(glosa.datos_extra.get("tipo_elemento") or "").strip().lower() == "procedimientos"

    def _procesar_rearmado_procedimiento(
        self,
        glosa,
        decision: Decision2108,
        bloque: Bloque2108Detectado,
        todas_filas_f2_actual: list[list[str]],
        año: str,
    ) -> Resultado2108:
        porcentaje = self._inferir_porcentaje_reac(glosa, decision, todas_filas_f2_actual)
        decision_proc = Decision2108Procedimiento(
            factura=glosa.factura,
            padre_soat=decision.codigo_soat_final,
            honorario_cirujano=decision.codigo_honorario_final,
            grupo_quirurgico=decision.grupo_quirurgico,
            porcentaje=porcentaje,
            fuente_padre=decision.fuente_padre,
            fuente_honorario=decision.fuente_honorario,
            confidence=decision.confianza_final,
            codigo_elemento_excel=str(glosa.datos_extra.get("codigo_elemento") or "").strip(),
        )
        rearmado = self.rearmador_procedimientos.rearmar_desde_reacondicionado(
            factura=glosa.factura,
            filas_reac=todas_filas_f2_actual,
            decision=decision_proc,
            anio=año,
        )

        reglas = list(dict.fromkeys(decision.reglas_aplicadas + rearmado.reglas))
        if rearmado.estado != "SUBSANADO_FIRME":
            return Resultado2108(
                todas_filas_f2=todas_filas_f2_actual,
                estado_detallado=rearmado.estado,
                justificacion=rearmado.motivo,
                codigo_soat=decision.codigo_soat_final,
                codigo_honorario=decision.codigo_honorario_final,
                codigo_reemplazar=decision.codigo_reemplazar_final,
                reglas_aplicadas=reglas,
                requiere_revision_manual=True,
            )

        baseline_total_reac = self._sumar_total_factura(todas_filas_f2_actual, glosa.factura)
        codigos_borrar = {code for code in {decision.codigo_soat_final, decision.codigo_honorario_final, decision.codigo_reemplazar_final} if code}
        nuevas_filas = reemplazar_lineas_en_furips2(
            todas_filas_f2_actual,
            glosa.factura,
            rearmado.block_rows,
            codigos_borrar,
            log_fn=lambda msg: self.log(msg),
            indices_a_borrar=rearmado.indices_a_reemplazar or bloque.current_indexes,
        )
        total_despues = self._sumar_total_factura(nuevas_filas, glosa.factura)
        if total_despues != baseline_total_reac:
            reglas.append("GUARDARRAIL_ECONOMIA_REAC")
            return Resultado2108(
                todas_filas_f2=todas_filas_f2_actual,
                estado_detallado="REQUIERE_REVISION",
                justificacion=(
                    "El rearmado del bloque no conserva exactamente la economía de la factura "
                    f"frente al reacondicionado base ({baseline_total_reac} -> {total_despues})."
                ),
                codigo_soat=decision.codigo_soat_final,
                codigo_honorario=decision.codigo_honorario_final,
                codigo_reemplazar=decision.codigo_reemplazar_final,
                reglas_aplicadas=reglas,
                requiere_revision_manual=True,
            )
        if not self._is_block_contiguous(glosa.factura, rearmado.block_rows, [fila for fila in nuevas_filas if get_campo(fila, f2.IDX_FACTURA) == glosa.factura]):
            reglas.append("BLOQUE_REARMADO_NO_CONTIGUO")
            return Resultado2108(
                todas_filas_f2=todas_filas_f2_actual,
                estado_detallado="REQUIERE_REVISION",
                justificacion="El bloque completo fue generado pero no quedó contiguo en el FURIPS2 final.",
                codigo_soat=decision.codigo_soat_final,
                codigo_honorario=decision.codigo_honorario_final,
                codigo_reemplazar=decision.codigo_reemplazar_final,
                reglas_aplicadas=reglas,
                requiere_revision_manual=True,
            )

        return Resultado2108(
            todas_filas_f2=nuevas_filas,
            estado_detallado="SUBSANADO_FIRME",
            justificacion=rearmado.motivo,
            codigo_soat=decision.codigo_soat_final,
            codigo_honorario=decision.codigo_honorario_final,
            codigo_reemplazar=decision.codigo_reemplazar_final,
            reglas_aplicadas=reglas,
            requiere_revision_manual=False,
        )

    def _filas_factura_indexadas(self, filas: list[list[str]], factura: str) -> list[tuple[int, list[str]]]:
        factura_norm = str(factura).strip()
        return [(idx, fila) for idx, fila in enumerate(filas) if get_campo(fila, f2.IDX_FACTURA) == factura_norm]

    def _inferir_porcentaje_reac(self, glosa, decision: Decision2108, filas: list[list[str]]) -> int:
        if not decision.datos_tarifa:
            return 100
        codigo_elemento_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        lineas_factura = [fila for fila in filas if get_campo(fila, f2.IDX_FACTURA) == glosa.factura]
        candidatos = []
        for fila in lineas_factura:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor <= 0:
                continue
            prioridad = 0
            if codigo == codigo_elemento_excel:
                prioridad = 4
            elif codigo == decision.codigo_reemplazar_final:
                prioridad = 3
            elif codigo == decision.codigo_soat_final:
                prioridad = 2
            elif codigo == decision.codigo_honorario_final:
                prioridad = 1
            if prioridad > 0:
                candidatos.append((prioridad, valor))
        if not candidatos:
            return 100
        _, valor_base = max(candidatos, key=lambda item: (item[0], item[1]))
        porcentaje, _ = detectar_porcentaje(valor_base, decision.datos_tarifa, prefijo="especialista")
        return porcentaje

    def _sumar_total_factura(self, filas: list[list[str]], factura: str) -> int:
        total = 0
        for fila in filas:
            if get_campo(fila, f2.IDX_FACTURA) != str(factura).strip():
                continue
            total += self._valor_economico_fila(fila)
        return total

    def _valor_economico_fila(self, fila: list[str]) -> int:
        return self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))

    def _reasignar_snapshot_resultados(
        self,
        resultados: list[tuple[Any, Resultado2108]],
        filas_seguras: list[list[str]],
    ) -> list[tuple[Any, Resultado2108]]:
        reasignados: list[tuple[Any, Resultado2108]] = []
        for glosa, resultado in resultados:
            reasignados.append((
                glosa,
                Resultado2108(
                    todas_filas_f2=filas_seguras,
                    estado_detallado=resultado.estado_detallado,
                    justificacion=resultado.justificacion,
                    codigo_soat=resultado.codigo_soat,
                    codigo_honorario=resultado.codigo_honorario,
                    codigo_reemplazar=resultado.codigo_reemplazar,
                    reglas_aplicadas=list(resultado.reglas_aplicadas),
                    requiere_revision_manual=resultado.requiere_revision_manual,
                ),
            ))
        return reasignados

    def _remap_invoice_indices(
        self,
        factura: str,
        filas_actuales: list[list[str]],
        filas_reac_indexadas: list[tuple[int, list[str]]],
        indices_originales: list[int],
    ) -> list[int]:
        if not indices_originales:
            return []

        firma_objetivo = Counter(
            self._line_signature(fila)
            for idx, fila in filas_reac_indexadas
            if idx in set(indices_originales)
        )
        if not firma_objetivo:
            return list(indices_originales)

        indices_actuales: list[int] = []
        factura_norm = str(factura or "").strip()
        for idx, fila in enumerate(filas_actuales):
            if get_campo(fila, f2.IDX_FACTURA) != factura_norm:
                continue
            firma = self._line_signature(fila)
            restantes = firma_objetivo.get(firma, 0)
            if restantes <= 0:
                continue
            indices_actuales.append(idx)
            firma_objetivo[firma] -= 1
        return indices_actuales or list(indices_originales)

    def _buscar_valor_codigo(self, lineas: list[tuple[int, list[str]]], codigo: str) -> int:
        for _, fila in lineas:
            if get_campo(fila, f2.IDX_CODIGO).strip() == codigo:
                return self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
        return 0

    def _build_expected_block(
        self,
        ctx: Factura2108Context,
        glosa,
        decision: Decision2108,
    ) -> Optional[ExpectedBlock2108]:
        parent_code = str(decision.codigo_soat_final or "").strip()
        if not self._codigo_padre_valido(parent_code):
            return None
        physical_codes = self._codigos_en_descripcion(ctx.texto_fisico)
        roles_fisicos, codigos_fisicos = self._roles_observados_desde_fisico(ctx.texto_fisico, decision, physical_codes)
        codigos_normativos = self._codigos_normativos_por_rol(decision)
        porcentaje = self._inferir_porcentaje_bloque(ctx, decision)
        valores_esperados = self._valores_tarifa_por_rol(decision, porcentaje)

        if valores_esperados:
            roles_observados = set(valores_esperados)
            codigos_observados = {role: codigo for role, codigo in codigos_normativos.items() if role in roles_observados and codigo}
        else:
            roles_observados = set(roles_fisicos)
            codigos_observados = dict(codigos_fisicos)

        if not roles_observados:
            roles_reac, codigos_reac = self._roles_visibles_en_reac_original(ctx, decision)
            roles_observados = set(roles_reac)
            codigos_observados.update({k: v for k, v in codigos_reac.items() if v})

        if roles_fisicos:
            roles_observados |= roles_fisicos
        if not roles_observados:
            roles_observados = {"cirujano"}

        codigos_observados.update({role: codigo for role, codigo in codigos_fisicos.items() if codigo})
        cirujano_normativo = str(codigos_normativos.get("cirujano") or (decision.datos_honorario or {}).get("codigo_honorario") or "").strip()
        codigos_observados.setdefault("cirujano", cirujano_normativo or str(decision.codigo_honorario_final or "").strip())

        baseline_unilinea = self._baseline_glosado_unilinea(ctx, decision, codigos_normativos)
        if baseline_unilinea is not None:
            role_principal, codigo_principal, valor_principal = baseline_unilinea
            roles_observados = {role_principal}
            codigos_observados = {role_principal: codigo_principal}
            valores_esperados = {role_principal: valor_principal}
            if "PRIORIZAR_BASELINE_GLOSADO_UNILINEA" not in decision.reglas_aplicadas:
                decision.reglas_aplicadas.append("PRIORIZAR_BASELINE_GLOSADO_UNILINEA")

        evidencia = self._snippet_fisico(ctx.texto_fisico, {parent_code, *[codigo for codigo in codigos_observados.values() if codigo]})
        return ExpectedBlock2108(
            parent_code=parent_code,
            grupo=str(decision.grupo_quirurgico or "").strip(),
            roles_observados=roles_observados,
            codigos_observados=codigos_observados,
            porcentaje=porcentaje,
            valores_esperados=valores_esperados,
            evidencia_texto=evidencia,
            confianza=decision.confianza_final,
            glosas=[glosa],
            decision=decision,
        )

    def _merge_expected_block(
        self,
        expected_blocks: list[ExpectedBlock2108],
        nuevo: ExpectedBlock2108,
        ctx: Factura2108Context,
    ) -> None:
        visible_instances = self._count_visible_parent_instances(ctx, nuevo.parent_code)
        allow_merge = visible_instances <= 1
        if not allow_merge:
            same_parent_seen = sum(1 for block in expected_blocks if block.parent_code == nuevo.parent_code)
            self._apply_local_visible_signature(nuevo, ctx, same_parent_seen)
        for actual in expected_blocks:
            if actual.parent_code != nuevo.parent_code:
                continue
            cir_actual = str(actual.codigos_observados.get("cirujano") or "").strip()
            cir_nuevo = str(nuevo.codigos_observados.get("cirujano") or "").strip()
            if cir_actual and cir_nuevo and cir_actual != cir_nuevo:
                continue
            if not allow_merge:
                continue
            actual.roles_observados |= set(nuevo.roles_observados)
            actual.codigos_observados.update({k: v for k, v in nuevo.codigos_observados.items() if v})
            actual.valores_esperados.update({k: v for k, v in nuevo.valores_esperados.items() if v > 0})
            if len(nuevo.valores_esperados) > len(actual.valores_esperados):
                actual.porcentaje = nuevo.porcentaje
            actual.glosas.extend(nuevo.glosas)
            if len(nuevo.evidencia_texto) > len(actual.evidencia_texto):
                actual.evidencia_texto = nuevo.evidencia_texto
            if actual.decision is None:
                actual.decision = nuevo.decision
            return
        expected_blocks.append(nuevo)

    def _count_visible_parent_instances(self, ctx: Factura2108Context, parent_code: str) -> int:
        parent_code_norm = str(parent_code or "").strip()
        if not parent_code_norm:
            return 0
        visibles_reac = self._count_parent_rows(ctx.furips_reac, parent_code_norm)
        visibles_orig = self._count_parent_rows(ctx.furips_orig, parent_code_norm)
        return max(visibles_reac, visibles_orig)

    def _count_parent_rows(self, lineas: list[tuple[int, list[str]]], parent_code: str) -> int:
        return sum(
            1
            for _, fila in lineas
            if get_campo(fila, f2.IDX_CODIGO).strip() == parent_code
            and get_campo(fila, f2.IDX_TIPO).strip() == "2"
        )

    def _apply_local_visible_signature(
        self,
        expected: ExpectedBlock2108,
        ctx: Factura2108Context,
        ordinal: int,
    ) -> None:
        signatures = self._visible_parent_signatures(ctx, expected.decision)
        if ordinal < 0 or ordinal >= len(signatures):
            return
        signature = signatures[ordinal]
        roles = set(signature.get("roles") or set())
        codes = dict(signature.get("codes") or {})
        values = dict(signature.get("values") or {})
        if not roles:
            return

        decision = expected.decision
        cirujano_codigo = str(expected.codigos_observados.get("cirujano") or "").strip()
        if not cirujano_codigo and decision is not None:
            cirujano_codigo = str(decision.codigo_honorario_final or "").strip()
        if not cirujano_codigo and decision is not None:
            cirujano_codigo = str((decision.datos_honorario or {}).get("codigo_honorario") or "").strip()

        expected.roles_observados = roles
        expected.codigos_observados.update({role: code for role, code in codes.items() if code})
        if cirujano_codigo:
            expected.codigos_observados["cirujano"] = cirujano_codigo
        valores_locales = {
            role: value
            for role, value in values.items()
            if role in roles and value > 0
        }
        if valores_locales:
            expected.valores_esperados = valores_locales
        elif expected.valores_esperados:
            expected.valores_esperados = {
                role: value
                for role, value in expected.valores_esperados.items()
                if role in roles
            }

    def _visible_parent_signatures(self, ctx: Factura2108Context, decision: Optional[Decision2108]) -> list[dict[str, Any]]:
        if decision is None:
            return []

        parent_code = str(decision.codigo_soat_final or "").strip()
        if not parent_code:
            return []

        reac_count = self._count_parent_rows(ctx.furips_reac, parent_code)
        lineas = ctx.furips_reac if reac_count > 0 else ctx.furips_orig
        honorario = str(decision.codigo_honorario_final or "").strip()
        grupo = str(decision.grupo_quirurgico or "").strip()
        codigos_grupo = set(obtener_codigos_grupo(grupo) or set()) if grupo else set()
        signatures: list[dict[str, Any]] = []

        idx = 0
        while idx < len(lineas):
            _, fila = lineas[idx]
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            tipo = get_campo(fila, f2.IDX_TIPO).strip()
            if codigo != parent_code or tipo != "2":
                idx += 1
                continue

            roles = {"cirujano"}
            codes = {"cirujano": honorario or parent_code}
            values: Dict[str, int] = {}
            valor_padre = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor_padre > 0:
                values["cirujano"] = valor_padre

            next_idx = idx + 1
            while next_idx < len(lineas):
                _, next_row = lineas[next_idx]
                next_tipo = get_campo(next_row, f2.IDX_TIPO).strip()
                next_code = get_campo(next_row, f2.IDX_CODIGO).strip()
                if next_tipo != "2":
                    break
                if next_code == parent_code:
                    break

                role = self._role_for_visible_signature(next_row, decision, codigos_grupo)
                if not role:
                    break

                roles.add(role)
                codes.setdefault(role, next_code)
                valor = self._safe_int(get_campo(next_row, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(next_row, f2.IDX_VLR_TOTAL))
                if valor > 0:
                    values[role] = valor
                next_idx += 1

            signatures.append({"roles": roles, "codes": codes, "values": values})
            idx = next_idx

        return signatures

    def _baseline_glosado_unilinea(
        self,
        ctx: Factura2108Context,
        decision: Decision2108,
        codigos_normativos: Dict[str, str],
    ) -> Optional[tuple[str, str, int]]:
        target_codes = {
            str(decision.codigo_soat_final or "").strip(),
            str(decision.codigo_honorario_final or "").strip(),
            str(decision.codigo_reemplazar_final or "").strip(),
            *[str(codigo or "").strip() for codigo in codigos_normativos.values()],
        }
        target_codes = {codigo for codigo in target_codes if codigo}
        if not target_codes:
            return None

        matches: list[tuple[str, int]] = []
        for _, fila in ctx.furips_reac:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            if codigo not in target_codes:
                continue
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor <= 0:
                continue
            matches.append((codigo, valor))

        if len(matches) != 1:
            return None

        codigo_base, valor_base = matches[0]
        codigo_visible = self._codigo_visible_principal(decision, codigo_base)
        role_visible = self._role_for_codigo_2108(codigo_visible)
        if not role_visible:
            role_visible = "cirujano"
        return role_visible, codigo_visible, valor_base

    def _codigo_visible_principal(self, decision: Decision2108, codigo_base: str) -> str:
        candidatos = [
            str(decision.codigo_honorario_final or "").strip(),
            str(decision.codigo_reemplazar_final or "").strip(),
            str(codigo_base or "").strip(),
            str((decision.datos_honorario or {}).get("codigo_honorario") or "").strip(),
            str(decision.codigo_soat_final or "").strip(),
        ]
        for codigo in candidatos:
            if not codigo:
                continue
            role = self._role_for_codigo_2108(codigo)
            if role:
                return codigo
        return str(codigo_base or "").strip()

    def _role_for_codigo_2108(self, codigo: str) -> str:
        codigo_norm = str(codigo or "").strip()
        if not codigo_norm:
            return ""
        renombre = buscar_renombre(codigo_norm) or {}
        return {
            "esp": "cirujano",
            "ane": "anestesia",
            "ayu": "ayudantia",
            "sal": "sala",
            "mat": "materiales",
        }.get(str(renombre.get("tipo") or "").strip(), "")

    def _role_for_visible_signature(
        self,
        fila: list[str],
        decision: Decision2108,
        codigos_grupo: set[str],
    ) -> str:
        codigo = get_campo(fila, f2.IDX_CODIGO).strip()
        if codigo in {
            str(decision.codigo_honorario_final or "").strip(),
            str(decision.codigo_soat_final or "").strip(),
        }:
            return "cirujano"
        renombre = buscar_renombre(codigo) or {}
        tipo = str(renombre.get("tipo") or "").strip()
        role = {
            "esp": "cirujano",
            "ane": "anestesia",
            "ayu": "ayudantia",
            "sal": "sala",
            "mat": "materiales",
        }.get(tipo, "")
        if role:
            return role
        descripcion = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()
        if "ANEST" in descripcion:
            return "anestesia"
        if "AYUD" in descripcion:
            return "ayudantia"
        if "SALA" in descripcion:
            return "sala"
        if "MATERIA" in descripcion or "SUTURA Y CURACION" in descripcion:
            return "materiales"
        if codigos_grupo and codigo not in codigos_grupo:
            return ""
        return ""

    def _resolve_expected_block(self, ctx: Factura2108Context, expected: ExpectedBlock2108) -> ResolvedBlock2108:
        decision = expected.decision
        parent_code = str(expected.parent_code or "").strip()
        honorario = str(
            (
                expected.codigos_observados.get("cirujano")
                or ((decision.datos_honorario or {}).get("codigo_honorario") if decision else "")
                or (decision.codigo_honorario_final if decision else "")
                or ""
            )
        ).strip()
        ambiguous = False
        ambiguity_reason = ""
        if decision is not None:
            padres_compatibles = self._buscar_padres_compatibles(expected.grupo, ctx.furips_orig, ctx.furips_reac)
            if len(padres_compatibles) > 1 and not self._tiene_ancla_fuerte(decision, expected.glosas[0], ctx.furips_orig, ctx.furips_reac):
                ambiguous = True
                ambiguity_reason = f"Existen múltiples padres compatibles en la factura ({', '.join(sorted(padres_compatibles))}) y no hay ancla fuerte para resolver el bloque."
        return ResolvedBlock2108(
            parent_code=parent_code,
            honorario_cirujano=honorario,
            grupo=expected.grupo,
            roles_observados=set(expected.valores_esperados or expected.roles_observados or {"cirujano"}),
            codigos_observados=dict(expected.codigos_observados or {}),
            porcentaje=expected.porcentaje,
            valores_esperados=dict(expected.valores_esperados or {}),
            glosas=list(expected.glosas),
            decision=decision,
            ambiguous=ambiguous,
            ambiguity_reason=ambiguity_reason,
        )

    def _protected_codes_for_other_blocks(
        self,
        resolved_blocks: list[ResolvedBlock2108],
        current_block: ResolvedBlock2108,
    ) -> set[str]:
        protected: set[str] = set()
        for block in resolved_blocks:
            if block is current_block:
                continue
            protected.add(str(block.parent_code or "").strip())
            protected.add(str(block.honorario_cirujano or "").strip())
            protected.update(
                str(codigo or "").strip()
                for codigo in dict(block.codigos_observados or {}).values()
                if str(codigo or "").strip()
            )
        return {codigo for codigo in protected if codigo}

    def _codigos_normativos_por_rol(self, decision: Decision2108) -> Dict[str, str]:
        codigos: Dict[str, str] = {}
        datos_honorario = dict(decision.datos_honorario or {})
        cirujano = str(datos_honorario.get("codigo_honorario") or decision.codigo_honorario_final or "").strip()
        if cirujano:
            codigos["cirujano"] = cirujano

        grupo = str(decision.grupo_quirurgico or datos_honorario.get("grupo_quirurgico") or "").strip()
        role_map = {
            "esp": "cirujano",
            "ane": "anestesia",
            "ayu": "ayudantia",
            "sal": "sala",
            "mat": "materiales",
        }
        if grupo:
            for codigo in sorted(obtener_codigos_grupo(grupo) or set()):
                renombre = buscar_renombre(codigo) or {}
                role = role_map.get(str(renombre.get("tipo") or "").strip())
                if role and codigo:
                    codigos.setdefault(role, str(codigo).strip())
        return codigos

    def _valores_tarifa_por_rol(self, decision: Decision2108, porcentaje: int) -> Dict[str, int]:
        tarifa = dict(decision.datos_tarifa or {})
        if not tarifa:
            return {}
        prefijos = {
            "cirujano": "especialista",
            "anestesia": "anestesiologia",
            "ayudantia": "ayudantia",
            "sala": "derechos_sala",
            "materiales": "materiales",
        }
        valores: Dict[str, int] = {}
        for role, prefijo in prefijos.items():
            valor = self._safe_int(tarifa.get(f"{prefijo}_{porcentaje}", 0))
            if valor > 0:
                valores[role] = valor
        return valores

    def _inferir_porcentaje_bloque(self, ctx: Factura2108Context, decision: Decision2108) -> int:
        tarifa = dict(decision.datos_tarifa or {})
        if not tarifa:
            return 100

        codigos_normativos = self._codigos_normativos_por_rol(decision)
        lineas_factura = [*ctx.furips_reac, *ctx.furips_orig]
        puntajes: Dict[int, int] = {100: 0, 75: 0, 50: 0}

        for pct in (100, 75, 50):
            esperados = self._valores_tarifa_por_rol(decision, pct)
            if not esperados:
                continue
            for _, fila in lineas_factura:
                codigo = get_campo(fila, f2.IDX_CODIGO).strip()
                valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
                if valor <= 0:
                    continue
                for role, esperado in esperados.items():
                    if esperado <= 0:
                        continue
                    if role == "cirujano" and codigo not in {
                        str(decision.codigo_soat_final or "").strip(),
                        str(decision.codigo_honorario_final or "").strip(),
                        str(decision.codigo_reemplazar_final or "").strip(),
                        str(codigos_normativos.get("cirujano") or "").strip(),
                    }:
                        continue
                    if role != "cirujano":
                        codigo_normativo = str(codigos_normativos.get(role) or "").strip()
                        if codigo_normativo and codigo != codigo_normativo:
                            continue
                    if self._valor_cerca(valor, esperado):
                        puntajes[pct] += 3
                    elif abs(valor - esperado) <= max(2000, int(esperado * 0.12)):
                        puntajes[pct] += 1

        mejor_pct = max(puntajes, key=lambda pct: (puntajes[pct], pct))
        return mejor_pct if puntajes[mejor_pct] > 0 else 100

    def _valor_cerca(self, actual: int, esperado: int) -> bool:
        if esperado <= 0:
            return actual == 0
        return abs(actual - esperado) / esperado <= 0.05

    def _roles_observados_desde_fisico(
        self,
        texto_fisico: str,
        decision: Decision2108,
        physical_codes: set[str],
    ) -> tuple[set[str], Dict[str, str]]:
        roles: set[str] = set()
        codigos: Dict[str, str] = {}
        if not texto_fisico:
            return roles, codigos

        parent_code = str(decision.codigo_soat_final or "").strip()
        honorario = str(decision.codigo_honorario_final or "").strip()
        datos_honorario = dict(decision.datos_honorario or {})

        if parent_code and parent_code in physical_codes:
            roles.add("cirujano")
        if honorario and honorario in physical_codes:
            renombre_honor = buscar_renombre(honorario) or {}
            tipo_honor = str(renombre_honor.get("tipo") or "").strip()
            role_honor = {
                "esp": "cirujano",
                "ane": "anestesia",
                "ayu": "ayudantia",
                "sal": "sala",
                "mat": "materiales",
            }.get(tipo_honor, "cirujano")
            roles.add(role_honor)
            codigos[role_honor] = honorario

        for role, key in {
            "anestesia": "codigo_anestesia",
            "ayudantia": "codigo_ayudantia",
            "sala": "codigo_sala",
            "materiales": "codigo_materiales",
        }.items():
            codigo = str(datos_honorario.get(key) or "").strip()
            if codigo and codigo in physical_codes:
                roles.add(role)
                codigos[role] = codigo

        texto_norm = str(texto_fisico or "").upper()
        if re.search(r"\bANEST(?:ESIA|ESIOLOGO|ESIOLOGIA)?\b", texto_norm):
            roles.add("anestesia")
        if re.search(r"\bAYUD(?:ANTE|ANTIA)?\b", texto_norm):
            roles.add("ayudantia")
        if re.search(r"\bSALA\b", texto_norm):
            roles.add("sala")

        return roles, codigos

    def _roles_visibles_en_reac_original(
        self,
        ctx: Factura2108Context,
        decision: Decision2108,
    ) -> tuple[set[str], Dict[str, str]]:
        roles = {"cirujano"}
        codigos: Dict[str, str] = {}
        grupo = str(decision.grupo_quirurgico or "").strip()
        codigos_grupo = set(obtener_codigos_grupo(grupo) or set()) if grupo else set()
        for _, fila in [*ctx.furips_reac, *ctx.furips_orig]:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor <= 0 and codigo != decision.codigo_soat_final:
                continue
            if codigo in {decision.codigo_honorario_final, decision.codigo_soat_final, decision.codigo_reemplazar_final}:
                roles.add("cirujano")
                if codigo == decision.codigo_honorario_final:
                    codigos["cirujano"] = codigo
                continue
            if codigos_grupo and codigo not in codigos_grupo:
                continue
            renombre = buscar_renombre(codigo)
            tipo = str((renombre or {}).get("tipo") or "").strip()
            role = {
                "esp": "cirujano",
                "ane": "anestesia",
                "ayu": "ayudantia",
                "sal": "sala",
                "mat": "materiales",
            }.get(tipo, "")
            if role:
                roles.add(role)
                codigos.setdefault(role, codigo)
        return roles, codigos

    def _snippet_fisico(self, texto_fisico: str, codigos: set[str]) -> str:
        texto = str(texto_fisico or "").replace("\r", " ").replace("\n", " ")
        if not texto:
            return ""
        for codigo in [codigo for codigo in codigos if codigo]:
            pos = texto.find(codigo)
            if pos >= 0:
                start = max(0, pos - 40)
                end = min(len(texto), pos + 120)
                return texto[start:end]
        return texto[:160]

    def _validar_bloque_final_por_roles(
        self,
        resolved: ResolvedBlock2108,
        nuevas_lineas: list[list[str]],
        factura_lines: list[list[str]],
        validar_valores_esperados: bool = True,
    ) -> bool:
        parent_count = sum(
            1
            for fila in nuevas_lineas
            if get_campo(fila, f2.IDX_CODIGO).strip() == resolved.parent_code
            and get_campo(fila, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
        )
        cir_count = sum(
            1
            for fila in nuevas_lineas
            if get_campo(fila, f2.IDX_CODIGO).strip() == resolved.honorario_cirujano
            or "HONORARIOS CIRUJANO" in get_campo(fila, f2.IDX_DESCRIPCION).upper()
        )
        if parent_count != 1 or cir_count != 1:
            return False
        required_roles = set(resolved.valores_esperados or resolved.roles_observados or {"cirujano"})
        roles_presentes = set()
        for fila in nuevas_lineas:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            desc = get_campo(fila, f2.IDX_DESCRIPCION).upper()
            if codigo == resolved.honorario_cirujano or "CIRUJANO" in desc:
                roles_presentes.add("cirujano")
            if codigo == str(resolved.codigos_observados.get("anestesia") or "").strip() or "ANEST" in desc:
                roles_presentes.add("anestesia")
            if codigo == str(resolved.codigos_observados.get("ayudantia") or "").strip() or "AYUD" in desc:
                roles_presentes.add("ayudantia")
            if codigo == str(resolved.codigos_observados.get("sala") or "").strip() or "SALA" in desc:
                roles_presentes.add("sala")
            if codigo == str(resolved.codigos_observados.get("materiales") or "").strip() or "MATERIA" in desc:
                roles_presentes.add("materiales")
        if required_roles - roles_presentes:
            return False
        if validar_valores_esperados:
            for role, esperado in (resolved.valores_esperados or {}).items():
                if esperado <= 0:
                    continue
                codigo_rol = resolved.honorario_cirujano if role == "cirujano" else str(resolved.codigos_observados.get(role) or "").strip()
                if not codigo_rol:
                    continue
                fila_role = next((fila for fila in nuevas_lineas if get_campo(fila, f2.IDX_CODIGO).strip() == codigo_rol), None)
                if fila_role is None:
                    return False
                valor_role = self._safe_int(get_campo(fila_role, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila_role, f2.IDX_VLR_TOTAL))
                if not self._valor_cerca(valor_role, esperado):
                    return False
        return self._is_block_contiguous(get_campo(nuevas_lineas[0], f2.IDX_FACTURA), nuevas_lineas, factura_lines)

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

        parent_like = [
            (idx, fila) for idx, fila in candidatas
            if get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final
        ]
        especialistas = [
            (idx, fila) for idx, fila in candidatas
            if self._es_candidato_especialista(fila, decision)
        ]
        especialistas_compatibles = [
            (idx, fila) for idx, fila in especialistas
            if self._codigo_es_compatible_con_objetivo(glosa, decision, fila)
        ]

        if parent_like:
            base = parent_like
            primaria = max(base, key=lambda item: self._score_parent_candidate(glosa, decision, item[1]))
        else:
            base = especialistas_compatibles or especialistas or candidatas
            primaria = max(base, key=lambda item: self._score_candidato_principal(glosa, decision, item[1]))

        idx_primario = primaria[0]

        seleccion = []
        mejor_especialista_idx = None
        if especialistas_compatibles:
            mejor_especialista_idx = max(especialistas_compatibles, key=lambda item: self._score_candidato_principal(glosa, decision, item[1]))[0]
        elif especialistas:
            mejor_especialista_idx = max(especialistas, key=lambda item: self._score_candidato_principal(glosa, decision, item[1]))[0]

        for idx, fila in candidatas:
            if abs(idx - idx_primario) > 12:
                continue
            if self._es_linea_de_otro_bloque(fila, decision):
                continue
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            rol = self._inferir_rol_linea(fila, decision)
            if codigo == decision.codigo_soat_final:
                seleccion.append((idx, fila))
                continue
            if rol == "parent" and codigo != decision.codigo_soat_final:
                continue
            if rol == "misc" and codigo not in {
                decision.codigo_soat_final,
                decision.codigo_honorario_final,
                decision.codigo_reemplazar_final,
                str(glosa.datos_extra.get("codigo_elemento") or "").strip(),
            }:
                continue
            if rol == "esp" and mejor_especialista_idx is not None and idx != mejor_especialista_idx:
                continue
            if rol == "esp" and especialistas_compatibles and not self._codigo_es_compatible_con_objetivo(glosa, decision, fila):
                continue
            seleccion.append((idx, fila))

        if primaria not in seleccion:
            seleccion.insert(0, primaria)

        seleccion.sort(key=lambda item: item[0])
        return seleccion

    def _score_parent_candidate(self, glosa, decision: Decision2108, fila: list[str]) -> int:
        score = self._score_candidato_principal(glosa, decision, fila)
        valor = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
        if get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final:
            score += 80
        if valor > 0:
            score += 25
        if self._safe_int(glosa.datos_extra.get("valor_glosado")) and valor == self._safe_int(glosa.datos_extra.get("valor_glosado")):
            score += 25
        return score

    def _bloque_tiene_parent_like(self, bloque: list[tuple[int, list[str]]], decision: Decision2108) -> bool:
        return any(get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_soat_final for _, fila in bloque)

    def _bloque_tiene_honorario_objetivo(self, bloque: list[tuple[int, list[str]]], decision: Decision2108) -> bool:
        return any(
            get_campo(fila, f2.IDX_CODIGO).strip() == decision.codigo_honorario_final
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) > 0
            for _, fila in bloque
        )

    def _elegir_bloque_base(
        self,
        decision: Decision2108,
        bloque_original: list[tuple[int, list[str]]],
        bloque_actual: list[tuple[int, list[str]]],
    ) -> list[tuple[int, list[str]]]:
        if decision.evidencia_fuerte and bloque_original:
            return bloque_original
        actual_tiene_parent = self._bloque_tiene_parent_like(bloque_actual, decision)
        actual_tiene_honor = self._bloque_tiene_honorario_objetivo(bloque_actual, decision)
        original_tiene_parent = self._bloque_tiene_parent_like(bloque_original, decision)
        original_tiene_honor = self._bloque_tiene_honorario_objetivo(bloque_original, decision)
        if actual_tiene_parent and actual_tiene_honor:
            return bloque_actual
        if original_tiene_parent and (original_tiene_honor or not actual_tiene_parent):
            return bloque_original
        return bloque_original or bloque_actual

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

    def _codigo_fisico_explicito_en_glosa(self, glosa) -> str:
        descripcion = str(getattr(glosa, "descripcion", "") or "")
        if not descripcion:
            return ""
        match = re.search(r"F[ÍI]SICO\s+SE\s+REGISTRA\s*\((39\d{3})\b", descripcion, re.IGNORECASE)
        if match:
            return str(match.group(1) or "").strip()
        codigos_desc = [codigo for codigo in self._codigos_en_descripcion(descripcion) if re.fullmatch(r"39\d{3}", codigo)]
        return codigos_desc[0] if len(codigos_desc) == 1 else ""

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
        descripcion_norm = str(descripcion or "").upper().strip()
        if not descripcion_norm:
            return True
        return self._descripcion_honorario_compatible(descripcion_norm, decision)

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

    def _tiene_ancla_fuerte(
        self,
        decision: Decision2108,
        glosa,
        lineas_original: list[tuple[int, list[str]]],
        lineas_actual: list[tuple[int, list[str]]],
    ) -> bool:
        codigo_excel = str(glosa.datos_extra.get("codigo_elemento") or "").strip()
        if codigo_excel and codigo_excel == str(decision.codigo_soat_final or "").strip():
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
        if decision.grupo_quirurgico and "GRUPO" in descripcion and f"GRUPO {decision.grupo_quirurgico}" not in descripcion:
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

    def _hay_duplicidad_logica(self, nuevas_lineas: list[list[str]], decision: Decision2108) -> bool:
        if not nuevas_lineas:
            return False
        padres_cero = [
            get_campo(fila, f2.IDX_CODIGO).strip()
            for fila in nuevas_lineas
            if get_campo(fila, f2.IDX_TIPO).strip() == "2"
            and self._safe_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
            and self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
        ]
        honorarios = [
            get_campo(fila, f2.IDX_CODIGO).strip()
            for fila in nuevas_lineas
            if "HONORARIOS CIRUJANO" in get_campo(fila, f2.IDX_DESCRIPCION).upper()
        ]
        return len(padres_cero) != len(set(padres_cero)) or len(honorarios) != len(set(honorarios))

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