"""
Pipeline Principal — Orquestador del Auditor FURIPS ADRES V4.0.
"""
import re
import os
import shutil
import uuid
import traceback
import json
import time
import hashlib
from datetime import datetime
from typing import Callable, List, Dict, Any

import config
from services.parser import parsear_furips, guardar_furips, get_campo
from services.excel_reader import leer_excel_glosas, Glosa
from services.glosa_router import get_config_glosa, es_soportado
from services.ai_extractor import extraer_codigos_con_ia
from services.furips2_processor import (
    filtrar_lineas_factura, detectar_porcentaje
)
from services.surgical_writer import (
    organizar_bloques_originales, reemplazar_lineas_en_furips2
)
from services.glosa_2103_fechas_processor import Glosa2103FechasProcessor
from services.glosa_2108_processor import Glosa2108Processor
from services.glosa_tipo_servicio_processor import GlosaTipoServicioProcessor
from database.db_connector import (
    obtener_datos_honorario, obtener_tarifa, buscar_soat_por_honorario,
    buscar_renombre, obtener_codigos_grupo
)
from services.ocr_service import buscar_pdf_factura, extraer_datos_factura_vision
from reports.excel_reporter import generar_reporte
from schemas import furips1_schema as f1
from schemas import furips2_schema as f2


class AuditorPipeline:
    def __init__(self, logger_cb: Callable[[str, str], None] = None):
        self.logger_cb = logger_cb
        self.errores = []
        self.correcciones = []
        self.resultados_glosas = []
        self.resultados_por_iden = {}
        self.procesados = set()
        self.ocr_cache = {}
        self.exitos = 0

    def log(self, mensaje: str, nivel: str = "INFO"):
        if self.logger_cb:
            self.logger_cb(mensaje, nivel)
        else:
            print(f"[{nivel}] {mensaje}")

    def _formatear_duracion(self, segundos: float) -> str:
        total = max(0, int(round(segundos)))
        horas, resto = divmod(total, 3600)
        minutos, segundos_final = divmod(resto, 60)
        partes = []
        if horas:
            partes.append(f"{horas}h")
        if minutos:
            partes.append(f"{minutos}min")
        if segundos_final or not partes:
            partes.append(f"{segundos_final}seg")
        return " ".join(partes)

    def _registrar_resultado_glosa(
        self,
        glosa: Glosa,
        estado: str,
        codigo_padre: str = "",
        codigo_honorario: str = "",
        detalle: str = "",
        repetida: bool = False,
    ):
        self.resultados_glosas.append({
            "fila_excel": glosa.fila_excel,
            "factura": glosa.factura,
            "codigo_glosa": glosa.codigo_glosa,
            "codigo_padre": codigo_padre,
            "codigo_honorario": codigo_honorario,
            "estado": estado,
            "detalle": detalle,
            "repetida": repetida,
        })

    def _procesar_glosa_tipo_servicio(
        self,
        glosa: Glosa,
        todas_filas_f2: List[List[str]],
        procesador: GlosaTipoServicioProcessor,
    ) -> List[List[str]]:
        resultado = procesador.procesar(glosa, todas_filas_f2)

        if resultado.accion == "CAMBIAR_TIPO" and resultado.matched_index is not None:
            self.correcciones.append({
                "factura": glosa.factura,
                "campo": "TIPO SERVICIO",
                "valor_anterior": resultado.tipo_anterior,
                "valor_nuevo": resultado.tipo_nuevo,
                "motivo": f"{glosa.codigo_glosa}: {resultado.detalle}",
            })

        if resultado.estado not in {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}:
            severidad = "WARN" if resultado.estado in {"REQUIERE_REVISION", "NO_SUBSANABLE_AUTOMATICO"} else "ERROR"
            self.errores.append({
                "factura": glosa.factura,
                "fila_num": glosa.fila_excel,
                "campo": "TIPO SERVICIO",
                "valor": glosa.codigo_glosa,
                "mensaje": resultado.detalle,
                "severidad": severidad,
            })

        self._registrar_resultado_glosa(
            glosa,
            resultado.estado,
            codigo_padre=resultado.codigo_elemento,
            detalle=resultado.detalle,
        )
        self.log(f"    [{resultado.estado}] {resultado.detalle}")
        return resultado.filas_f2

    def _procesar_glosa_2103_fechas(
        self,
        glosa: Glosa,
        todas_filas_f1: List[List[str]],
        procesador: Glosa2103FechasProcessor,
    ) -> List[List[str]]:
        resultado = procesador.procesar(glosa, todas_filas_f1)

        if resultado.estado == "SUBSANADO_FIRME" and resultado.campo_objetivo:
            self.correcciones.append({
                "factura": glosa.factura,
                "campo": f"FURIPS1 {resultado.campo_objetivo}",
                "valor_anterior": resultado.fecha_anterior_furips1 or resultado.fecha_actual_detectada or "",
                "valor_nuevo": resultado.fecha_nueva_furips1 or resultado.fecha_nueva or "",
                "motivo": f"2103: {resultado.motivo}",
            })
        elif resultado.estado not in {"IGNORAR_FUERA_DE_ALCANCE"}:
            self.errores.append({
                "factura": glosa.factura,
                "fila_num": glosa.fila_excel,
                "campo": "FURIPS1 FECHAS",
                "valor": glosa.codigo_glosa,
                "mensaje": resultado.motivo,
                "severidad": "WARN" if resultado.estado == "REQUIERE_REVISION" else "ERROR",
            })

        codigo_padre = resultado.campo_objetivo or ""
        self._registrar_resultado_glosa(
            glosa,
            resultado.estado,
            codigo_padre=codigo_padre,
            detalle=resultado.motivo,
        )
        self.log(f"    [{resultado.estado}] {resultado.motivo}")
        return resultado.filas_f1

    def _buscar_factura_furips1_en_mem(self, filas_f1: List[List[str]], numero_factura: str):
        factura_norm = str(numero_factura or "").strip()
        for fila in filas_f1:
            if get_campo(fila, f1.IDX_FACTURA) == factura_norm:
                fecha_egreso = get_campo(fila, f1.IDX_FECHA_EGRESO)
                año = f1.extraer_año_egreso(fecha_egreso)
                return año, fila
        return None, None

    def _obtener_valor_referencia(self, lineas_factura: List[List[str]], codigos: set) -> int:
        valores = []
        codigos_norm = {str(c).strip() for c in codigos if c and str(c).strip().lower() != "none"}
        for fila in lineas_factura:
            cod = get_campo(fila, f2.IDX_CODIGO).strip()
            if cod not in codigos_norm:
                continue
            try:
                valor = int(float(get_campo(fila, f2.IDX_VLR_TOTAL) or 0))
            except Exception:
                valor = 0
            if valor > 0:
                valores.append(valor)
        return max(valores, default=0)

    def _normalizar_codigos_extraidos(
        self,
        glosa: Glosa,
        codigo_soat: str,
        codigo_honorario: str,
        codigo_reemp: str,
        codigo_elemento_excel: str,
        lineas_factura: List[List[str]],
        año: str,
    ):
        codigo_soat = (codigo_soat or "").strip()
        codigo_honorario = (codigo_honorario or "").strip()
        codigo_reemp = (codigo_reemp or "").strip()
        codigo_elemento_excel = (codigo_elemento_excel or "").strip()

        datos_soat = obtener_datos_honorario(codigo_soat) if codigo_soat else None
        datos_soat_excel = obtener_datos_honorario(codigo_elemento_excel) if codigo_elemento_excel else None

        # Caso 0: la IA devuelve un honorario 39xxx como si fuera el padre, pero el Excel ya trae
        # el procedimiento glosado y ese sí existe como SOAT padre en la BD.
        if (
            codigo_elemento_excel
            and codigo_soat
            and codigo_elemento_excel != codigo_soat
            and datos_soat_excel
            and re.fullmatch(r"39\d{3}", codigo_soat)
        ):
            codigo_honorario = codigo_honorario or codigo_soat
            codigo_soat = codigo_elemento_excel
            codigo_reemp = codigo_reemp or codigo_elemento_excel
            datos_soat = datos_soat_excel
            self.log(
                f"  ℹ Normalización: se preservó el padre del Excel {codigo_elemento_excel} y se interpretó {codigo_honorario} como honorario físico."
            )

        # Caso 1: La IA invirtió padre y honorario. Ej: padre=39007, honorario=16347.
        if codigo_honorario and codigo_honorario != codigo_soat:
            datos_padre_desde_honorario = obtener_datos_honorario(codigo_honorario)
            if not datos_soat and datos_padre_desde_honorario:
                honorario_bd = str(datos_padre_desde_honorario.get("codigo_honorario", "")).strip()
                if not honorario_bd or honorario_bd == codigo_soat:
                    codigo_soat_original = codigo_soat
                    codigo_soat = str(datos_padre_desde_honorario.get("codigo_soat") or codigo_honorario).strip()
                    codigo_honorario = honorario_bd or codigo_soat_original
                    if not codigo_reemp:
                        codigo_reemp = codigo_soat_original
                    datos_soat = datos_padre_desde_honorario
                    self.log(
                        f"  ℹ Normalización: se corrigió inversión padre/honorario en {glosa.factura} → padre {codigo_soat}, honorario {codigo_honorario}."
                    )

        # Caso 2: La IA reportó solo el honorario especialista como si fuera SOAT.
        if not datos_soat and codigo_soat:
            renombre = buscar_renombre(codigo_soat)
            if renombre and renombre.get("tipo") == "esp":
                valor_ref = self._obtener_valor_referencia(
                    lineas_factura,
                    {codigo_soat, codigo_honorario, codigo_reemp},
                )
                candidatos = buscar_soat_por_honorario(codigo_soat, valor_ref, año)
                if candidatos:
                    codigos_factura = {get_campo(f, f2.IDX_CODIGO).strip() for f in lineas_factura}
                    elegido = next(
                        (row for row in candidatos if str(row.get("codigo_soat", "")).strip() in codigos_factura),
                        None,
                    )
                    if not elegido and len(candidatos) == 1:
                        elegido = candidatos[0]
                    if elegido:
                        codigo_soat_original = codigo_soat
                        codigo_soat = str(elegido.get("codigo_soat", "")).strip() or codigo_soat
                        codigo_honorario = str(elegido.get("codigo_honorario", "")).strip() or codigo_soat_original
                        if not codigo_reemp or codigo_reemp == codigo_soat_original:
                            codigo_reemp = codigo_soat_original
                        datos_soat = elegido
                        self.log(
                            f"  ℹ Normalización: el código {codigo_soat_original} se interpretó como honorario; se recuperó el padre {codigo_soat}."
                        )

        if datos_soat and not codigo_honorario:
            codigo_honorario = str(datos_soat.get("codigo_honorario", "")).strip()

        return codigo_soat, codigo_honorario, codigo_reemp

    def _validar_bloque_minimo(
        self,
        lineas_factura: List[List[str]],
        codigo_soat: str,
        codigo_honorario: str,
    ) -> bool:
        tiene_padre = False
        tiene_cirujano = not codigo_honorario

        for fila in lineas_factura:
            cod = get_campo(fila, f2.IDX_CODIGO).strip()
            desc = get_campo(fila, f2.IDX_DESCRIPCION).strip().upper()
            try:
                cantidad = int(float(get_campo(fila, f2.IDX_CANTIDAD) or 0))
            except Exception:
                cantidad = 0
            try:
                valor_total = int(float(get_campo(fila, f2.IDX_VLR_TOTAL) or 0))
            except Exception:
                valor_total = 0

            if cod == codigo_soat and cantidad == 0 and valor_total == 0:
                tiene_padre = True

            # Aceptar tanto el formato antiguo con guión como el nuevo con espacio
            if codigo_honorario and cod == codigo_honorario and (
                f"{codigo_soat}-HONORARIOS CIRUJANO" in desc
                or f"{codigo_soat} HONORARIOS CIRUJANO" in desc
            ):
                tiene_cirujano = True

        return tiene_padre and tiene_cirujano

    def _es_glosa_2108_procedimiento(self, glosa: Glosa) -> bool:
        return (
            str(glosa.codigo_glosa or "").strip() == "2108"
            and str(glosa.datos_extra.get("tipo_elemento") or "").strip().lower() == "procedimientos"
        )

    def _safe_int(self, value: Any) -> int:
        try:
            return int(float(str(value or 0)))
        except Exception:
            return 0

    def _capturar_snapshot_economico(self, filas_f2: List[List[str]]) -> Dict[str, Any]:
        por_factura: Dict[str, Dict[str, Any]] = {}
        total_7 = 0
        total_8 = 0

        for fila in filas_f2 or []:
            factura = get_campo(fila, f2.IDX_FACTURA).strip()
            valor_7 = self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            valor_8 = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM))
            total_7 += valor_7
            total_8 += valor_8
            item = por_factura.setdefault(
                factura,
                {
                    "total_7": 0,
                    "total_8": 0,
                    "filas": 0,
                },
            )
            item["total_7"] += valor_7
            item["total_8"] += valor_8
            item["filas"] += 1

        for item in por_factura.values():
            item["checksum"] = hashlib.sha1(
                f"{int(item.get('total_7', 0))}|{int(item.get('total_8', 0))}".encode("utf-8")
            ).hexdigest()

        return {
            "total_7": total_7,
            "total_8": total_8,
            "por_factura": por_factura,
            "filas": [list(fila) for fila in filas_f2 or []],
        }

    def _validar_guardrail_economico(self, snapshot: Dict[str, Any], filas_f2: List[List[str]]) -> Dict[str, Any]:
        actual = self._capturar_snapshot_economico(filas_f2)
        mismatches: List[Dict[str, Any]] = []
        facturas = set(snapshot.get("por_factura", {}).keys()) | set(actual.get("por_factura", {}).keys())
        for factura in sorted(facturas):
            antes = snapshot.get("por_factura", {}).get(factura, {})
            despues = actual.get("por_factura", {}).get(factura, {})
            if (
                int(antes.get("total_7", 0)) != int(despues.get("total_7", 0))
                or int(antes.get("total_8", 0)) != int(despues.get("total_8", 0))
                or str(antes.get("checksum", "")) != str(despues.get("checksum", ""))
            ):
                mismatches.append(
                    {
                        "factura": factura,
                        "antes_total_7": int(antes.get("total_7", 0)),
                        "despues_total_7": int(despues.get("total_7", 0)),
                        "antes_total_8": int(antes.get("total_8", 0)),
                        "despues_total_8": int(despues.get("total_8", 0)),
                    }
                )

        ok = (
            int(snapshot.get("total_7", 0)) == int(actual.get("total_7", 0))
            and int(snapshot.get("total_8", 0)) == int(actual.get("total_8", 0))
            and not mismatches
        )
        return {
            "ok": ok,
            "mismatches": mismatches,
            "snapshot": actual,
        }

    def _revertir_facturas_desde_snapshot(
        self,
        snapshot: Dict[str, Any],
        filas_actuales: List[List[str]],
        facturas_objetivo: set[str],
    ) -> List[List[str]]:
        facturas_objetivo = {str(factura or "").strip() for factura in facturas_objetivo if str(factura or "").strip()}
        if not facturas_objetivo:
            return [list(fila) for fila in filas_actuales or []]

        snapshot_rows = [list(fila) for fila in snapshot.get("filas", [])]
        actual_por_factura: Dict[str, List[List[str]]] = {}
        orden_facturas: List[str] = []
        vistas: set[str] = set()

        for fila in snapshot_rows:
            factura = get_campo(fila, f2.IDX_FACTURA).strip()
            if factura not in vistas:
                vistas.add(factura)
                orden_facturas.append(factura)

        for fila in filas_actuales or []:
            factura = get_campo(fila, f2.IDX_FACTURA).strip()
            actual_por_factura.setdefault(factura, []).append(list(fila))

        snapshot_por_factura: Dict[str, List[List[str]]] = {}
        for fila in snapshot_rows:
            factura = get_campo(fila, f2.IDX_FACTURA).strip()
            snapshot_por_factura.setdefault(factura, []).append(list(fila))

        filas_finales: List[List[str]] = []
        emitidas: set[str] = set()
        for factura in orden_facturas:
            if factura in facturas_objetivo:
                filas_finales.extend(snapshot_por_factura.get(factura, []))
            else:
                filas_finales.extend(actual_por_factura.get(factura, snapshot_por_factura.get(factura, [])))
            emitidas.add(factura)

        for factura, filas in actual_por_factura.items():
            if factura not in emitidas:
                filas_finales.extend(filas)

        return filas_finales

    def _construir_contexto_factura_2108(
        self,
        factura: str,
        filas_f2: List[List[str]],
        invoice_dir: str | None,
    ) -> tuple[str, str]:
        datos_pdf_str = ""
        texto_fisico = ""
        ruta_pdf = buscar_pdf_factura(invoice_dir, factura)
        if ruta_pdf:
            if ruta_pdf in self.ocr_cache:
                datos_ocr = self.ocr_cache[ruta_pdf]
            else:
                self.log(f"  🔍 Factura física encontrada: {os.path.basename(ruta_pdf)}. Ejecutando OCR Vision...")
                datos_ocr = extraer_datos_factura_vision(ruta_pdf)
                self.ocr_cache[ruta_pdf] = datos_ocr

            if "error" not in datos_ocr:
                items = []
                for item in datos_ocr.get("TABLA_DE_ITEMS", [])[:40]:
                    codigo = str(item.get("codigo") or "").strip()
                    descripcion = str(item.get("descripcion") or "").strip()
                    cantidad = str(item.get("cantidad") or "").strip()
                    valor = str(item.get("valor_total") or "").strip()
                    items.append(f"- CODIGO: {codigo} | DESC: {descripcion} | CANT: {cantidad} | TOTAL: {valor}")
                texto_fisico = "\n".join(items)
                datos_pdf_str = f"\n\nFACTURA FÍSICA (Resumen OCR):\n{texto_fisico}"
            else:
                self.log(f"  ⚠ Error en OCR Vision: {datos_ocr.get('error')}", "WARN")

        lineas_factura_str = "\n".join(
            [
                f"- CONSEC: {get_campo(f, f2.IDX_CONSECUTIVO)} | CODIGO: {get_campo(f, f2.IDX_CODIGO)} | DESC: {get_campo(f, f2.IDX_DESCRIPCION)} | VAL7: {get_campo(f, f2.IDX_VLR_TOTAL)} | VAL8: {get_campo(f, f2.IDX_VLR_RECLAM)}"
                for f in filas_f2
                if get_campo(f, f2.IDX_FACTURA) == factura
            ]
        )
        texto_enriquecido = (
            f"FACTURA {factura}\n\nMEDIO MAGNÉTICO (Líneas Facturadas):\n{lineas_factura_str}"
            f"{datos_pdf_str}"
        )
        return texto_enriquecido, texto_fisico

    def _procesar_grupo_2108_procedimientos(
        self,
        factura: str,
        glosas_factura: List[Glosa],
        todas_filas_f1: List[List[str]],
        todas_filas_f2_original: List[List[str]],
        todas_filas_f2: List[List[str]],
        procesador_2108: Glosa2108Processor,
        invoice_dir: str | None,
    ) -> List[List[str]]:
        año, _ = self._buscar_factura_furips1_en_mem(todas_filas_f1, factura)
        if not año:
            año = "2024"

        texto_enriquecido, texto_fisico = self._construir_contexto_factura_2108(
            factura,
            todas_filas_f2,
            invoice_dir,
        )
        resultado_factura = procesador_2108.procesar_factura_procedimientos(
            glosas_factura=glosas_factura,
            texto_enriquecido=texto_enriquecido,
            texto_fisico=texto_fisico,
            todas_filas_f2_original=todas_filas_f2_original,
            todas_filas_f2_actual=todas_filas_f2,
            año=año,
        )

        estados_ok = {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}
        for item in resultado_factura.resultados_glosa:
            estado = str(item.get("estado") or "").upper()
            detalle = str(item.get("detalle") or "")
            if estado not in estados_ok:
                self.errores.append(
                    {
                        "factura": item.get("factura", factura),
                        "fila_num": item.get("fila_excel"),
                        "campo": "2108 PROCEDIMIENTOS",
                        "valor": item.get("codigo_glosa", "2108"),
                        "mensaje": f"[{estado}] {detalle}",
                        "severidad": "WARN" if estado == "REQUIERE_REVISION" else "ERROR",
                    }
                )

            self._registrar_resultado_glosa(
                item["glosa"],
                estado,
                codigo_padre=item.get("codigo_padre", ""),
                codigo_honorario=item.get("codigo_honorario", ""),
                detalle=detalle,
                repetida=bool(item.get("repetida")),
            )
            self.log(f"    [{estado}] {detalle}")

        return resultado_factura.todas_filas_f2

    def ejecutar(self, ruta_excel: str, ruta_furips1: str, ruta_furips2: str, salida_dir: str = None, job_id: str = None, invoice_dir: str = None) -> dict:
        inicio = time.perf_counter()
        if not job_id:
            job_id = str(uuid.uuid4())[:8]
        
        self.log(f"--- Iniciando Auditoría Job {job_id} ---")
        
        if not salida_dir:
            salida_dir = config.OUTPUT_DIR

        # 1. Leer Glosas
        try:
            glosas_leidas = leer_excel_glosas(ruta_excel, solo_quirurgicas_2108=False)
            glosas = [glosa for glosa in glosas_leidas if es_soportado(glosa.codigo_glosa)]
            glosas_omitidas = len(glosas_leidas) - len(glosas)
            self.log(f"1. Se cargaron {len(glosas_leidas)} glosas del Excel.")
            self.log(f"2. Glosas soportadas para auditoria: {len(glosas)}")
            if glosas_omitidas > 0:
                self.log(f"  ℹ Se omitieron {glosas_omitidas} glosas con codigos no soportados.")
        except Exception as e:
            return self._finalizar(job_id, salida_dir, ruta_furips2, {"error": str(e)}, "ERROR_EXCEL")

        todas_filas_f1 = parsear_furips(ruta_furips1, f1.NUM_COLUMNAS) or []
        todas_filas_f2 = parsear_furips(ruta_furips2, f2.NUM_COLUMNAS)
        todas_filas_f2_original = [list(fila) for fila in todas_filas_f2]
        procesador_2103 = Glosa2103FechasProcessor()
        procesador_2108 = Glosa2108Processor(log_fn=self.log)
        procesador_tipo_servicio = GlosaTipoServicioProcessor()
        snapshot_economico_f2 = self._capturar_snapshot_economico(todas_filas_f2)
        grupos_2108_proc: Dict[str, List[Glosa]] = {}
        for glosa in glosas:
            if self._es_glosa_2108_procedimiento(glosa):
                grupos_2108_proc.setdefault(glosa.factura, []).append(glosa)
        facturas_2108_procesadas: set[str] = set()

        # 2. Procesar
        for i, glosa in enumerate(glosas, 1):
            if self._es_glosa_2108_procedimiento(glosa):
                if glosa.factura in facturas_2108_procesadas:
                    continue
                facturas_2108_procesadas.add(glosa.factura)
                glosas_factura = grupos_2108_proc.get(glosa.factura, [glosa])
                self.log(
                    f"▶ Grupo 2108 {i}/{len(glosas)}: Factura {glosa.factura} | "
                    f"{len(glosas_factura)} glosa(s) procedimientos"
                )
                try:
                    todas_filas_f2 = self._procesar_grupo_2108_procedimientos(
                        glosa.factura,
                        glosas_factura,
                        todas_filas_f1,
                        todas_filas_f2_original,
                        todas_filas_f2,
                        procesador_2108,
                        invoice_dir,
                    )
                except Exception as e:
                    for glosa_factura in glosas_factura:
                        self.errores.append({
                            "factura": glosa_factura.factura,
                            "fila_num": glosa_factura.fila_excel,
                            "campo": "2108 PROCEDIMIENTOS",
                            "valor": glosa_factura.codigo_glosa,
                            "mensaje": str(e),
                            "severidad": "CRÍTICO"
                        })
                        self._registrar_resultado_glosa(
                            glosa_factura,
                            "ERROR",
                            detalle=str(e),
                        )
                    self.log(f"  ✗ Error en grupo 2108 de {glosa.factura}: {str(e)}", "ERROR")
                    self.log(traceback.format_exc(), "DEBUG")
                continue

            self.log(f"▶ Glosa {i}/{len(glosas)}: Factura {glosa.factura} | Código {glosa.codigo_glosa}")
            
            try:
                if procesador_2103.aplica_a_glosa(glosa):
                    todas_filas_f1 = self._procesar_glosa_2103_fechas(
                        glosa,
                        todas_filas_f1,
                        procesador_2103,
                    )
                    continue

                if procesador_tipo_servicio.aplica_a_glosa(glosa):
                    todas_filas_f2 = self._procesar_glosa_tipo_servicio(
                        glosa,
                        todas_filas_f2,
                        procesador_tipo_servicio,
                    )
                    continue

                año, _ = self._buscar_factura_furips1_en_mem(todas_filas_f1, glosa.factura)
                if not año:
                    año = "2024"

                lineas_factura_actual = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]

                # 2.2 OCR: Buscar y procesar factura física
                datos_pdf_str = ""
                ruta_pdf = buscar_pdf_factura(invoice_dir, glosa.factura)
                if ruta_pdf:
                    if ruta_pdf in self.ocr_cache:
                        datos_ocr = self.ocr_cache[ruta_pdf]
                    else:
                        self.log(f"  🔍 Factura física encontrada: {os.path.basename(ruta_pdf)}. Ejecutando OCR Vision...")
                        datos_ocr = extraer_datos_factura_vision(ruta_pdf)
                        self.ocr_cache[ruta_pdf] = datos_ocr
                    
                    if "error" not in datos_ocr:
                        # Optimización de Contexto: Solo pasamos campos clave para no saturar tokens
                        resumen_items = [f"{it.get('codigo')} - {it.get('descripcion')}" for it in datos_ocr.get('TABLA_DE_ITEMS', [])]
                        datos_pdf_str = f"\\n\\nFACTURA FÍSICA (Resumen OCR):\\n" + "\\n".join(resumen_items[:40]) # Límite para ahorrar
                    else:
                        self.log(f"  ⚠ Error en OCR Vision: {datos_ocr.get('error')}", "WARN")

                # --- Enriquecer contexto para la IA ---
                # Pasamos las líneas originales del medio magnético y la factura física a la IA
                lineas_factura_str = "\\n".join([
                    f"- CÓDIGO: {get_campo(f, f2.IDX_CODIGO)} | DESC: {get_campo(f, f2.IDX_DESCRIPCION)} | VALOR: {get_campo(f, f2.IDX_VLR_TOTAL)}"
                    for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura
                ])
                texto_enriquecido = (
                    f"TEXTO GLOSA:\\n{glosa.descripcion}\\n\\n"
                    f"MEDIO MAGNÉTICO (Líneas Facturadas):\\n{lineas_factura_str}"
                    f"{datos_pdf_str}"
                )

                # 2.3 Extraer IA
                config_g = get_config_glosa(glosa.codigo_glosa)
                datos_ia = extraer_codigos_con_ia(texto_enriquecido, config_g)
                
                codigo_soat = (datos_ia.get("codigo_soat_padre") or "").strip()
                codigo_honorario = (datos_ia.get("codigo_honorario_cobrado") or "").strip()
                codigo_reemp = (datos_ia.get("codigo_a_reemplazar") or "").strip()
                codigo_elemento_excel = str(glosa.datos_extra.get("codigo_elemento", "")).strip()
                descripcion_glosa = (glosa.descripcion or "").upper()
                if codigo_elemento_excel:
                    lineas_cod_excel = [
                        fila for fila in lineas_factura_actual
                        if get_campo(fila, f2.IDX_CODIGO).strip() == codigo_elemento_excel
                    ]
                    if lineas_cod_excel and codigo_reemp != codigo_elemento_excel:
                        self.log(
                            f"  ℹ Priorizando código glosado del Excel {codigo_elemento_excel} sobre código a reemplazar inferido {codigo_reemp or 'N/D'}."
                        )
                        codigo_reemp = codigo_elemento_excel

                    codigos_factura_actual = {get_campo(f, f2.IDX_CODIGO).strip() for f in lineas_factura_actual}
                    if (
                        lineas_cod_excel
                        and codigo_soat
                        and codigo_soat not in codigos_factura_actual
                        and codigo_elemento_excel in codigos_factura_actual
                        and not re.fullmatch(r"39\d{3}", codigo_elemento_excel)
                    ):
                        self.log(
                            f"  ℹ Ajuste de consistencia: SOAT IA '{codigo_soat}' no está en factura; se usa código del Excel '{codigo_elemento_excel}'."
                        )
                        codigo_soat = codigo_elemento_excel

                if (
                    "SIN CODIGO SOAT" in descripcion_glosa
                    and not codigo_soat
                    and not codigo_elemento_excel
                    and not codigo_honorario
                ):
                    self.log("  ⚠ Glosa marcada como 'SIN CODIGO SOAT'. Se clasifica como NO SUBSANABLE para quirúrgicos.", "WARN")
                    self._registrar_resultado_glosa(
                        glosa,
                        "NO SUBSANABLE",
                        codigo_honorario=codigo_honorario,
                        detalle="El soporte reporta ausencia de código SOAT; no es posible reconstruir bloque quirúrgico válido automáticamente.",
                    )
                    continue

                # --- Lógica de Recuperación (Proceso Inverso) ---
                if (not codigo_soat or codigo_soat.lower() == "none") and codigo_honorario:
                    self.log(f"  [INFO] SOAT faltante. Intentando recuperacion por honorario {codigo_honorario}...")
                    # Buscar el valor real del honorario en las filas ya cargadas (sin re-leer disco)
                    v_ref_busqueda = 0
                    for fila_scan in lineas_factura_actual:
                        if get_campo(fila_scan, f2.IDX_CODIGO).strip() == codigo_honorario:
                            try: v_ref_busqueda = int(float(get_campo(fila_scan, f2.IDX_VLR_TOTAL)))
                            except: pass
                            break
                    self.log(f"  ℹ Valor ref. del honorario {codigo_honorario} en FURIPS: ${v_ref_busqueda:,}")
                    posibles_soat = buscar_soat_por_honorario(codigo_honorario, v_ref_busqueda, año)
                    if posibles_soat:
                        # Si hay un código a reemplazar reportado (ej: 1313), ver si encaja con las opciones
                        soat_elegido = str(posibles_soat[0].get("codigo_soat", "")).strip()
                        if codigo_reemp:
                            for p in posibles_soat:
                                if str(p.get("codigo_soat", "")).strip() == codigo_reemp:
                                    soat_elegido = codigo_reemp
                                    break
                        codigo_soat = soat_elegido
                        self.log(f"  ✓ SOAT recuperado: {codigo_soat}")
                    else:
                        self.log(f"  ⚠ No se encontró ningún SOAT para el honorario {codigo_honorario} en la base de datos.", "WARN")

                codigo_soat, codigo_honorario, codigo_reemp = self._normalizar_codigos_extraidos(
                    glosa,
                    codigo_soat,
                    codigo_honorario,
                    codigo_reemp,
                    codigo_elemento_excel,
                    lineas_factura_actual,
                    año,
                )

                if glosa.codigo_glosa != "2108" and (not codigo_soat or codigo_soat.lower() == "none"):
                    self.log(f"  ✗ Sin código SOAT para procesar. Ignorando factura.", "ERROR")
                    self._registrar_resultado_glosa(
                        glosa,
                        "NO SUBSANADO",
                        codigo_honorario=codigo_honorario,
                        detalle="La extracción no permitió identificar un código padre SOAT válido.",
                    )
                    continue

                clave_iden = {
                    "codigo_soat": str(codigo_soat or "").strip(),
                    "codigo_honorario": str(codigo_honorario or "").strip(),
                    "codigo_elemento": str(codigo_elemento_excel or "").strip(),
                    "codigo_reemplazo": str(codigo_reemp or "").strip(),
                }
                if not any(clave_iden.values()):
                    clave_iden = {"fila_excel": f"fila-{glosa.fila_excel}"}
                iden_proc = (glosa.factura, tuple(sorted(clave_iden.items())))
                if iden_proc in self.procesados:
                    self.log(f"  ℹ Ya procesado: {clave_iden}.")
                    estado_previo = self.resultados_por_iden.get(iden_proc, "NO SUBSANADO")
                    self._registrar_resultado_glosa(
                        glosa,
                        estado_previo,
                        codigo_soat,
                        codigo_honorario,
                        detalle=f"Glosa repetida. Se reutilizó el resultado previo para el bloque {codigo_soat or codigo_honorario or codigo_elemento_excel}.",
                        repetida=True,
                    )
                    continue

                # --- Snapshot ANTES ---
                lineas_fact_antes = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]

                if glosa.codigo_glosa == "2108":
                    resultado_2108 = procesador_2108.procesar(
                        glosa,
                        texto_enriquecido,
                        todas_filas_f2_original,
                        todas_filas_f2,
                        año,
                    )
                    todas_filas_f2 = resultado_2108.todas_filas_f2
                    codigo_soat = resultado_2108.codigo_soat
                    codigo_honorario = resultado_2108.codigo_honorario
                    codigo_reemp = resultado_2108.codigo_reemplazar
                    estado = resultado_2108.estado_detallado
                    justificacion = resultado_2108.justificacion
                    if resultado_2108.reglas_aplicadas:
                        justificacion = f"{justificacion} | Reglas: {', '.join(resultado_2108.reglas_aplicadas)}"
                else:
                    # 2.4 Corregir
                    todas_filas_f2 = self._corregir_cirugia(
                        glosa, codigo_soat, codigo_honorario, codigo_reemp, todas_filas_f2, año, iden_proc
                    )

                    # --- Estrategia de Validación Híbrida (Ahorro + Seguridad) ---
                    lineas_fact_despues = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]
                    subsanado_algo = self._validar_bloque_minimo(lineas_fact_despues, codigo_soat, codigo_honorario)
                    
                    # REGLA: Si la confianza de extracción fue ALTA, confiamos en la validación algorítmica.
                    # Si fue MEDIA/BAJA, usamos la IA para una segunda opinión (Seguridad ante Falsos Positivos).
                    confianza = datos_ia.get("confianza", "baja")
                    
                    if confianza == "alta" or not subsanado_algo:
                        estado = "SUBSANADO" if subsanado_algo else "NO SUBSANADO"
                        justificacion = f"Validación Algorítmica: El código {codigo_soat} {'aparece' if subsanado_algo else 'no se encontró'} en el resultado."
                    else:
                        self.log(f"  🤖 Confianza '{confianza}' no es alta. Solicitando auditoría de seguridad a la IA...")
                        from services.ai_extractor import auditar_resultado_final
                        res_ia = auditar_resultado_final(
                            glosa.descripcion,
                            lineas_fact_antes,
                            lineas_fact_despues,
                            expected_parent=codigo_soat,
                            expected_honorario=codigo_honorario,
                        )
                        estado = res_ia.get('estado', 'NO SUBSANADO')
                        justificacion = f"IA Auditoría: {res_ia.get('justificacion', 'Sin detalles')}"
                
                if estado not in {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}:
                    self.errores.append({
                        "factura": glosa.factura,
                        "fila_num": glosa.fila_excel,
                        "campo": "Validación Híbrida",
                        "valor": glosa.codigo_glosa,
                        "mensaje": f"[{estado}] {justificacion}",
                        "severidad": "ERROR"
                    })

                self.resultados_por_iden[iden_proc] = estado
                self._registrar_resultado_glosa(
                    glosa,
                    estado,
                    codigo_soat,
                    codigo_honorario,
                    justificacion,
                )
                
                self.log(f"    [{estado}] {justificacion}")

            except Exception as e:
                self.errores.append({
                    "factura": glosa.factura,
                    "fila_num": glosa.fila_excel,
                    "campo": "Procesamiento",
                    "valor": glosa.codigo_glosa,
                    "mensaje": str(e),
                    "severidad": "CRÍTICO"
                })
                self._registrar_resultado_glosa(
                    glosa,
                    "ERROR",
                    detalle=str(e),
                )
                self.log(f"  ✗ Error en {glosa.factura}: {str(e)}", "ERROR")
                self.log(traceback.format_exc(), "DEBUG")

        guardrail_economico = self._validar_guardrail_economico(snapshot_economico_f2, todas_filas_f2)
        guardrail_revertido = False
        if not guardrail_economico["ok"]:
            guardrail_revertido = True
            self.log("[GUARDRAIL] Se detectó ruptura económica frente al reacondicionado base. Revirtiendo solo las facturas con diferencia.", "ERROR")
            facturas_con_diferencia = {
                str(item.get("factura") or "").strip()
                for item in guardrail_economico.get("mismatches", [])
                if str(item.get("factura") or "").strip()
            }
            for mismatch in guardrail_economico.get("mismatches", []):
                self.log(
                    f"[GUARDRAIL] Factura {mismatch.get('factura')}: "
                    f"V7 {mismatch.get('antes_total_7')} -> {mismatch.get('despues_total_7')} | "
                    f"V8 {mismatch.get('antes_total_8')} -> {mismatch.get('despues_total_8')}",
                    "ERROR",
                )
                self.errores.append({
                    "factura": mismatch.get("factura", ""),
                    "fila_num": "",
                    "campo": "GUARDRAIL ECONÓMICO",
                    "valor": "FURIPS2",
                    "mensaje": (
                        f"Perfil económico alterado: V7 {mismatch.get('antes_total_7')} -> {mismatch.get('despues_total_7')} | "
                        f"V8 {mismatch.get('antes_total_8')} -> {mismatch.get('despues_total_8')}"
                    ),
                    "severidad": "CRÍTICO",
                })
            todas_filas_f2 = self._revertir_facturas_desde_snapshot(
                snapshot_economico_f2,
                todas_filas_f2,
                facturas_con_diferencia,
            )
            for resultado in self.resultados_glosas:
                if resultado.get("factura") in facturas_con_diferencia and resultado.get("estado") in {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}:
                    resultado["estado"] = "REQUIERE_REVISION"
                    detalle_base = str(resultado.get("detalle") or "")
                    resultado["detalle"] = f"{detalle_base} | Revertido por guardrail económico de la factura."

            guardrail_post_reversion = self._validar_guardrail_economico(snapshot_economico_f2, todas_filas_f2)
            if not guardrail_post_reversion["ok"]:
                self.log("[GUARDRAIL] Persisten diferencias después del rollback por factura. Revirtiendo el archivo completo al snapshot seguro.", "ERROR")
                todas_filas_f2 = [list(fila) for fila in snapshot_economico_f2.get("filas", [])]
        else:
            self.log("[GUARDRAIL] Validación económica global OK frente al reacondicionado base.")

        # 3. Guardar FURIPS corregido (obligatorio)
        os.makedirs(salida_dir, exist_ok=True)
        nombre_f1 = f"FURIPS1_corregido_{job_id}.txt"
        ruta_salida_f1 = os.path.abspath(os.path.join(salida_dir, nombre_f1))
        nombre_f2      = f"FURIPS2_corregido_{job_id}.txt"
        ruta_salida_f2 = os.path.abspath(os.path.join(salida_dir, nombre_f2))
        guardar_furips(todas_filas_f1, ruta_salida_f1)
        guardar_furips(todas_filas_f2, ruta_salida_f2)
        self.log(f"  ✓ FURIPS 1 guardado en: {ruta_salida_f1}")
        self.log(f"  ✓ FURIPS 2 guardado en: {ruta_salida_f2}")

        # 4. Reporte Excel (opcional, no debe bloquear la descarga)
        estados_exitosos = {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}
        estados_neutros = {"IGNORAR_FUERA_DE_ALCANCE"}
        glosas_exitosas = sum(1 for resultado in self.resultados_glosas if resultado.get("estado") in estados_exitosos)
        glosas_neutras = sum(1 for resultado in self.resultados_glosas if resultado.get("estado") in estados_neutros)
        glosas_fallidas = len(self.resultados_glosas) - glosas_exitosas - glosas_neutras
        resumen_stats = {
            "facturas_procesadas" : len(set(g.factura for g in glosas)),
            "glosas_analizadas"   : len(glosas),
            "glosas_exitosas"     : glosas_exitosas,
            "glosas_fallidas"     : glosas_fallidas,
            "lineas_corregidas"   : len(self.correcciones),
            "errores_validacion"  : len(self.errores),
            "advertencias"        : 0,
            "archivos_generados"  : nombre_f2,
        }

        nombre_rep  = f"reporte_auditoria_{job_id}.xlsx"
        ruta_reporte = os.path.abspath(os.path.join(salida_dir, nombre_rep))
        try:
            generar_reporte(self.correcciones, self.errores, resumen_stats, ruta_reporte, self.resultados_glosas)
            self.log(f"  ✓ Reporte Excel guardado en: {ruta_reporte}")
        except Exception as ex_rep:
            self.log(f"  ⚠ Reporte Excel no generado: {ex_rep} (el FURIPS sí está disponible)", "WARN")
            ruta_reporte = None

        resumen_final = {
            "status"             : "completed",
            "furips1_corregido"  : ruta_salida_f1,
            "furips2_corregido"  : ruta_salida_f2,
            "reporte_excel"      : ruta_reporte,
            "resumen"            : resumen_stats,
            "stats"              : resumen_stats,
            "guardrail_economico": {
                "ok": bool(guardrail_economico.get("ok")),
                "revertido": guardrail_revertido,
                "facturas_con_diferencia": len(guardrail_economico.get("mismatches", [])),
            },
        }
        duracion_segundos = time.perf_counter() - inicio
        duracion_humana = self._formatear_duracion(duracion_segundos)
        resumen_stats["duracion_segundos"] = round(duracion_segundos, 2)
        resumen_stats["duracion_humana"] = duracion_humana
        resumen_final["duracion_segundos"] = round(duracion_segundos, 2)
        resumen_final["duracion_humana"] = duracion_humana
        self.log(f"=== Este proceso se demoro {duracion_humana} ===")
        self.log(f"=== Auditoría completada. Job {job_id} ===")
        return resumen_final

    def _corregir_cirugia(self, glosa, codigo_soat, codigo_honorario_fisico, codigo_reemp, todas_filas_f2, año, iden_proc):
        lineas_factura = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]
        datos_honorario = obtener_datos_honorario(codigo_soat)
        
        if not datos_honorario:
            self.log(f"  ⚠ SOAT {codigo_soat} no mapeado en honorarios. Usando normalización canteada (fallback).", "WARN")
            # Extraer año de la factura para recuperar tarifas si es posible
            datos_honorario = {
                "codigo_soat": codigo_soat,
                "codigo_honorario": "",  # Se intentará deducir del código padre
                "grupo_quirurgico": "00", # Se intentará extraer de la descripción
                "_tarifa_cache": obtener_tarifa(codigo_soat, año) # Fallback a tarifas del SOAT
            }

        cod_h = str(datos_honorario.get("codigo_honorario", "")).strip()
        grupo_quirurgico = str(datos_honorario.get("grupo_quirurgico", "")).strip()
        
        # Override de honorario si el soporte físico reporta uno distinto al normativo
        if codigo_honorario_fisico and cod_h and codigo_honorario_fisico != cod_h and codigo_honorario_fisico != codigo_soat:
            self.log(f"  [WARN] Se inyectó honorario físico {codigo_honorario_fisico} que DIFIERE del normativo ({cod_h}) para el SOAT {codigo_soat}.")
            datos_honorario["codigo_honorario"] = codigo_honorario_fisico
            cod_h = codigo_honorario_fisico
            
            # Registrar aviso sutil para el reporte final
            self.correcciones.append({
                "factura": glosa.factura,
                "campo": "HONORARIO FÍSICO PRIORIZADO",
                "valor_anterior": cod_h,
                "valor_nuevo": codigo_honorario_fisico,
                "motivo": f"Se aplicó {codigo_honorario_fisico} según IA, pero la BD recomendaba {cod_h}."
            })

        # --- AISLAMIENTO POR GRUPO ---
        # Obtener los códigos que pertenecen EXCLUSIVAMENTE a este grupo quirúrgico
        codigos_del_grupo = obtener_codigos_grupo(grupo_quirurgico) if grupo_quirurgico else set()
        self.log(f"  Grupo Quirúrgico: {grupo_quirurgico} | Componentes del grupo en BD: {sorted(codigos_del_grupo)}")

        # Códigos base: SOAT padre + honorario cirujano + código glosado a reemplazar
        c_reemp_norm = str(codigo_reemp).strip() if codigo_reemp else ""
        codigos_directos = {c for c in {codigo_soat, cod_h, c_reemp_norm} if c and c.lower() != "none"}
        codigos_buscar   = set(codigos_directos)

        # Recolectar líneas de la factura
        # Aislamiento por vecindad: limita componentes de grupo a los cercanos al bloque glosado
        # para evitar contaminar con otros procedimientos de la misma factura.
        anchors = []
        for idx, fila in enumerate(lineas_factura):
            c_f = get_campo(fila, f2.IDX_CODIGO).strip()
            if c_f in codigos_directos or f"0{c_f}" in codigos_directos:
                anchors.append(idx)

        ventana_vecindad = 8

        lineas_err = []
        for idx, f in enumerate(lineas_factura):
            c_f = get_campo(f, f2.IDX_CODIGO).strip()
            if not c_f:
                continue

            # ¿Es el cirujano/SOAT directo, o el código glosado MALO que queremos quitar?
            es_quirurgico = c_f in codigos_directos or f"0{c_f}" in codigos_directos

            # ¿Pertenece al mismo grupo quirúrgico en BD?
            if not es_quirurgico and c_f in codigos_del_grupo:
                if not anchors or min(abs(idx - a) for a in anchors) <= ventana_vecindad:
                    es_quirurgico = True
                    codigos_buscar.add(c_f)

            if es_quirurgico:
                lineas_err.append(f)

        if not lineas_err:
            self.log(f"  ⚠ Ninguna línea recolectada para {codigo_soat} (Reemplazo: {codigo_reemp}). Sin cambios.")
            return todas_filas_f2

        # Determinar consecutivo base
        consecutivo = max((int(get_campo(f, f2.IDX_CONSECUTIVO) or 0) for f in lineas_factura), default=0) + 1

        # Detección de porcentaje
        v_esp_ref = 0
        for f_o in lineas_err:
            c_f = get_campo(f_o, f2.IDX_CODIGO).strip()
            if c_f == cod_h or c_f == codigo_soat or (c_reemp_norm and c_f == c_reemp_norm):
                try: v_esp_ref = int(float(get_campo(f_o, f2.IDX_VLR_TOTAL)))
                except: pass
                break
        
        tarifa_cache = obtener_tarifa(cod_h, año)
        msg_pct = "100%"
        if tarifa_cache:
            _, msg_pct = detectar_porcentaje(v_esp_ref, tarifa_cache, prefijo='especialista')
        
        self.log(f"  • {msg_pct}")
        self.log(f"  2.5 Reordenando bloque quirúrgico ({len(lineas_err)} líneas originales)...")

        nuevas = organizar_bloques_originales(
            glosa.factura,
            codigo_soat,
            lineas_err,
            {**datos_honorario, "codigo_soat": codigo_soat, "_tarifa_cache": tarifa_cache},
            consecutivo,
            codigo_reemplazar=codigo_reemp,
            buscar_renombre_fn=buscar_renombre,
            log_fn=self.log
        )

        if not nuevas:
            self.log(f"  ✗ El reorganizador no generó líneas. Quizá no identificó el cirujano. FURIPS sin cambios.", "ERROR")
            return todas_filas_f2

        self.log(f"  ✓ Bloque reorganizado ({len(nuevas)} líneas):")
        for nl in nuevas:
            self.log(f"    OUT: [{nl[f2.IDX_CODIGO]}] {nl[f2.IDX_DESCRIPCION][:45]} → ${nl[f2.IDX_VLR_TOTAL]}")

        self.correcciones.append({
            "factura": glosa.factura, 
            "campo": "BLOQUE QUIRÚRGICO", 
            "valor_anterior": f"Grupo {codigo_soat} disperso", 
            "valor_nuevo": f"{len(nuevas)} filas unificadas", 
            "motivo": "Reorganización contigua Sección 3.5 ADRES"
        })

        # Limpieza y Reemplazo
        # Limpieza y Reemplazo: Asegurar que el SOAT y el honorario a reemplazar se limpien
        cod_obs = (codigos_buscar | {codigo_reemp, codigo_soat}) - {None, ""}
        res = reemplazar_lineas_en_furips2(
            todas_filas_f2,
            glosa.factura,
            nuevas,
            {str(c) for c in cod_obs if str(c).lower() != 'none'},
            log_fn=self.log
        )
        self.procesados.add(iden_proc)
        return res

    def _finalizar(self, job_id, salida_dir, ruta_furips2_orig, resumen, status) -> dict:
        self.log(f"Fin del proceso: {status}")
        return resumen
