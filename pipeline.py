"""
Pipeline Principal — Orquestador del Auditor FURIPS ADRES V4.0.
"""
import os
import shutil
import uuid
import traceback
import json
from datetime import datetime
from typing import Callable, List, Dict, Any

import config
from services.parser import parsear_furips, guardar_furips, get_campo
from services.excel_reader import leer_excel_glosas, Glosa
from services.glosa_router import get_config_glosa, es_soportado
from services.furips1_reader import buscar_factura_furips1
from services.ai_extractor import extraer_codigos_con_ia
from services.furips2_processor import (
    filtrar_lineas_factura, detectar_porcentaje
)
from services.surgical_writer import (
    organizar_bloques_originales, reemplazar_lineas_en_furips2
)
from database.db_connector import (
    obtener_datos_honorario, obtener_tarifa, buscar_soat_por_honorario,
    buscar_renombre, obtener_codigos_grupo
)
from services.ocr_service import buscar_pdf_factura, extraer_datos_factura_vision
from reports.excel_reporter import generar_reporte
from schemas import furips2_schema as f2


class AuditorPipeline:
    def __init__(self, logger_cb: Callable[[str, str], None] = None):
        self.logger_cb = logger_cb
        self.errores = []
        self.correcciones = []
        self.procesados = set()
        self.ocr_cache = {}
        self.exitos = 0

    def log(self, mensaje: str, nivel: str = "INFO"):
        if self.logger_cb:
            self.logger_cb(mensaje, nivel)
        else:
            print(f"[{nivel}] {mensaje}")

    def ejecutar(self, ruta_excel: str, ruta_furips1: str, ruta_furips2: str, salida_dir: str = None, job_id: str = None, invoice_dir: str = None) -> dict:
        if not job_id:
            job_id = str(uuid.uuid4())[:8]
        
        self.log(f"--- Iniciando Auditoría Job {job_id} ---")
        
        if not salida_dir:
            salida_dir = config.OUTPUT_DIR

        # 1. Leer Glosas
        try:
            glosas = leer_excel_glosas(ruta_excel)
            self.log(f"1. Se cargaron {len(glosas)} glosas del Excel.")
        except Exception as e:
            return self._finalizar(job_id, salida_dir, ruta_furips2, {"error": str(e)}, "ERROR_EXCEL")

        todas_filas_f2 = parsear_furips(ruta_furips2, f2.NUM_COLUMNAS)

        # 2. Procesar
        for i, glosa in enumerate(glosas, 1):
            self.log(f"▶ Glosa {i}/{len(glosas)}: Factura {glosa.factura} | Código {glosa.codigo_glosa}")
            
            try:
                if not es_soportado(glosa.codigo_glosa):
                    self.log(f"  ⚠ Código {glosa.codigo_glosa} no soportado. Saltando.")
                    continue

                año, _ = buscar_factura_furips1(ruta_furips1, glosa.factura)
                if not año:
                    año = "2024"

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
                        datos_pdf_str = f"\\n\\nFACTURA FÍSICA (Extraído vía OCR Vision):\\n{json.dumps(datos_ocr, indent=2)}"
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

                # --- Lógica de Recuperación (Proceso Inverso) ---
                if (not codigo_soat or codigo_soat.lower() == "none") and codigo_honorario:
                    self.log(f"  [INFO] SOAT faltante. Intentando recuperacion por honorario {codigo_honorario}...")
                    # Buscar el valor real del honorario en las filas ya cargadas (sin re-leer disco)
                    v_ref_busqueda = 0
                    for fila_scan in todas_filas_f2:
                        if (get_campo(fila_scan, f2.IDX_FACTURA) == glosa.factura
                                and get_campo(fila_scan, f2.IDX_CODIGO).strip() == codigo_honorario):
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

                if not codigo_soat or codigo_soat.lower() == "none":
                    self.log(f"  ✗ Sin código SOAT para procesar. Ignorando factura.", "ERROR")
                    continue

                iden_proc = (glosa.factura, codigo_soat)
                if iden_proc in self.procesados:
                    self.log(f"  ℹ Ya procesado: {codigo_soat}.")
                    continue

                # --- Snapshot ANTES ---
                lineas_fact_antes = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]

                # 2.4 Corregir
                todas_filas_f2 = self._corregir_cirugia(
                    glosa, codigo_soat, codigo_honorario, codigo_reemp, todas_filas_f2, año, iden_proc
                )

                # --- Snapshot DESPUÉS y Revisión IA ---
                lineas_fact_despues = [f for f in todas_filas_f2 if get_campo(f, f2.IDX_FACTURA) == glosa.factura]
                from services.ai_extractor import auditar_resultado_final
                self.log(f"  🤖 Solicitando revisión heurística de IA...")
                res_ia = auditar_resultado_final(glosa.descripcion, lineas_fact_antes, lineas_fact_despues)
                
                estado = res_ia.get('estado', 'ERROR')
                justificacion = res_ia.get('justificacion', '')
                self.log(f"    [{estado}] {justificacion}")
                
                if estado != "SUBSANADO":
                    self.errores.append({
                        "factura": glosa.factura,
                        "fila_num": glosa.fila_excel,
                        "campo": "Revisión Final IA",
                        "valor": glosa.codigo_glosa,
                        "mensaje": f"[{estado}] {justificacion}",
                        "severidad": "ERROR"
                    })
                else:
                    self.exitos += 1
                
                if res_ia.get('recomendacion'):
                    self.log(f"    Nota: {res_ia.get('recomendacion')}")

            except Exception as e:
                self.errores.append({
                    "factura": glosa.factura,
                    "fila_num": glosa.fila_excel,
                    "campo": "Procesamiento",
                    "valor": glosa.codigo_glosa,
                    "mensaje": str(e),
                    "severidad": "CRÍTICO"
                })
                self.log(f"  ✗ Error en {glosa.factura}: {str(e)}", "ERROR")
                self.log(traceback.format_exc(), "DEBUG")

        # 3. Guardar FURIPS corregido (obligatorio)
        os.makedirs(salida_dir, exist_ok=True)
        nombre_f2      = f"FURIPS2_corregido_{job_id}.txt"
        ruta_salida_f2 = os.path.abspath(os.path.join(salida_dir, nombre_f2))
        guardar_furips(todas_filas_f2, ruta_salida_f2)
        self.log(f"  ✓ FURIPS 2 guardado en: {ruta_salida_f2}")

        # 4. Reporte Excel (opcional, no debe bloquear la descarga)
        resumen_stats = {
            "facturas_procesadas" : len(set(g.factura for g in glosas)),
            "glosas_analizadas"   : len(glosas),
            "glosas_exitosas"     : self.exitos,
            "errores_validacion"  : len(self.errores),
            "advertencias"        : 0,
            "archivos_generados"  : nombre_f2,
        }

        nombre_rep  = f"reporte_auditoria_{job_id}.xlsx"
        ruta_reporte = os.path.abspath(os.path.join(salida_dir, nombre_rep))
        try:
            generar_reporte(self.correcciones, self.errores, resumen_stats, ruta_reporte)
            self.log(f"  ✓ Reporte Excel guardado en: {ruta_reporte}")
        except Exception as ex_rep:
            self.log(f"  ⚠ Reporte Excel no generado: {ex_rep} (el FURIPS sí está disponible)", "WARN")
            ruta_reporte = None

        resumen_final = {
            "status"             : "completed",
            "furips2_corregido"  : ruta_salida_f2,
            "reporte_excel"      : ruta_reporte,
            "stats"              : resumen_stats,
        }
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
        lineas_err = []
        for f in lineas_factura:
            c_f = get_campo(f, f2.IDX_CODIGO).strip()
            if not c_f:
                continue

            # ¿Es el cirujano/SOAT directo, o el código glosado MALO que queremos quitar?
            es_quirurgico = c_f in codigos_directos or f"0{c_f}" in codigos_directos

            # ¿Pertenece al mismo grupo quirúrgico en BD?
            if not es_quirurgico and c_f in codigos_del_grupo:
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
