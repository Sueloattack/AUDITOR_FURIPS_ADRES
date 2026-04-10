import os
import json
import logging
import sys
import argparse
from datetime import datetime

# Asegurar que el directorio raíz está en el path (independiente del CWD)
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)   # CWD = raíz del proyecto para que los paths relativos funcionen

import config
from pipeline import AuditorPipeline
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.post_reforzar_2108_v2 import reforzar_post_2108_v2
from services.parser import parsear_furips, get_campo
from schemas import furips2_schema as f2

# Wrapper para forzar utf-8 e ignorar errores en stdout (por Windows charmap)
sys.stdout.reconfigure(encoding='utf-8')

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join('log', 'test_gigante.log'), mode='w', encoding='utf-8')
    ]
)

def run_test_gigante(modo_target: str = "glosado", ejecutar_post: bool = True):
    print("--- Iniciando prueba gigante: reacondicionamiento + auditoria ---")
    print(f"--- Modo target de reacondicionamiento: {modo_target} ---")
    
    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir = os.path.abspath(os.path.join(config.OUTPUT_DIR, "test_gigante"))
    salida_reac_dir = os.path.join(salida_dir, "reacondicionado")
    salida_aud_dir = os.path.join(salida_dir, "auditoria")
    
    invoice_dir = os.path.join(os.getcwd(), "Pruebas")
    job_id_reac = "test_gigante_reac"
    job_id_aud = "test_gigante_aud"

    try:
        resultado_reac = reacondicionar_desde_excel(
            ruta_excel=ruta_excel,
            ruta_furips1=ruta_f1,
            ruta_furips2=ruta_f2,
            salida_dir=salida_reac_dir,
            job_id=job_id_reac,
            modo_target=modo_target,
            logger_cb=lambda msg, lvl: logging.info(msg),
        )

        print("\n--- Reacondicionamiento completado con éxito ---")
        print(f"Resultados en: {salida_reac_dir}")
        print(json.dumps(resultado_reac.get("resumen_control"), indent=2, ensure_ascii=False))

        ruta_f2_reac = resultado_reac.get("furips2_reacondicionado")
        if not ruta_f2_reac or not os.path.exists(ruta_f2_reac):
            raise RuntimeError("No se generó el FURIPS2 reacondicionado para la auditoría.")

        filas = parsear_furips(ruta_f2_reac, f2.NUM_COLUMNAS) or []

        # Debug solicitado: revisar 3 facturas con lineas reales en FURIPS2 y verificar items.
        facturas_dbg = []
        for item in (resultado_reac.get("resumen_facturas") or []):
            if item.get("estado") != "MANEJAR":
                continue
            factura = item.get("factura")
            lineas_fact = [f for f in filas if get_campo(f, f2.IDX_FACTURA) == factura]
            if lineas_fact:
                facturas_dbg.append(factura)
            if len(facturas_dbg) >= 3:
                break

        print("\n--- Debug 3 facturas en FURIPS2 reacondicionado ---")
        for factura in facturas_dbg:
            print(f"\nFactura: {factura}")
            lineas_fact = [f for f in filas if get_campo(f, f2.IDX_FACTURA) == factura]
            print(f"Lineas conservadas: {len(lineas_fact)}")
            for fila in lineas_fact[:8]:
                print({
                    "tipo": get_campo(fila, f2.IDX_TIPO),
                    "codigo": get_campo(fila, f2.IDX_CODIGO),
                    "desc": get_campo(fila, f2.IDX_DESCRIPCION)[:80],
                    "vlr7": get_campo(fila, f2.IDX_VLR_TOTAL),
                    "vlr8": get_campo(fila, f2.IDX_VLR_RECLAM),
                })

        print("\n--- Iniciando auditoría sobre FURIPS2 reacondicionado ---")
        pipeline = AuditorPipeline(logger_cb=lambda msg, lvl: logging.info(msg))
        resultado_aud = pipeline.ejecutar(
            ruta_excel=os.path.abspath(ruta_excel),
            ruta_furips1=os.path.abspath(ruta_f1),
            ruta_furips2=os.path.abspath(ruta_f2_reac),
            salida_dir=salida_aud_dir,
            job_id=job_id_aud,
            invoice_dir=os.path.abspath(invoice_dir),
        )

        print("\n--- Auditoría completada con éxito ---")
        print(f"Resultados en: {salida_aud_dir}")
        print(json.dumps(resultado_aud.get("resumen"), indent=2, ensure_ascii=False))

        resultado_post = {"omitido": True, "motivo": "postprocesamiento deshabilitado por bandera"}
        if ejecutar_post:
            print("\n--- Ejecutando post-auditoria 2108 segura sobre reacondicionado ---")
            reporte_excel = resultado_aud.get("reporte_excel")
            furips2_corregido = resultado_aud.get("furips2_corregido")
            if not reporte_excel or not os.path.exists(reporte_excel):
                raise RuntimeError("No se encontró reporte_excel para ejecutar post-refuerzo 2108 v2.")
            if not furips2_corregido or not os.path.exists(furips2_corregido):
                raise RuntimeError("No se encontró furips2_corregido para ejecutar post-refuerzo 2108 v2.")

            facturas_zip = os.path.join(invoice_dir, "FACTURAS.zip")
            if not os.path.exists(facturas_zip):
                raise RuntimeError(f"No se encontró ZIP de facturas requerido: {facturas_zip}")

            reporte_post = os.path.join(salida_aud_dir, f"reporte_auditoria_final_{job_id_aud}.xlsx")
            furips2_post = os.path.join(salida_aud_dir, f"FURIPS2_corregido_final_{job_id_aud}.txt")

            resultado_post = reforzar_post_2108_v2(
                report_path=reporte_excel,
                furips2_corr_path=furips2_corregido,
                furips2_orig_path=os.path.abspath(ruta_f2),
                furips2_reac_path=os.path.abspath(ruta_f2_reac),
                facturas_zip_path=os.path.abspath(facturas_zip),
                out_report_path=reporte_post,
                out_furips2_path=furips2_post,
                mode="seguro",
                log_fn=lambda msg: logging.info(msg),
            )

            print("\n--- Post-auditoria 2108 segura completada ---")
            print(json.dumps(resultado_post, indent=2, ensure_ascii=False))
        else:
            print("\n--- Post-auditoria omitida por configuración (--sin-post) ---")

        print("\n--- Resumen combinado ---")
        print(json.dumps({
            "reacondicionamiento": {
                "furips2_reacondicionado": ruta_f2_reac,
                "duracion_humana": resultado_reac.get("duracion_humana"),
                "resumen_control": resultado_reac.get("resumen_control"),
            },
            "auditoria": {
                "furips2_corregido": resultado_aud.get("furips2_corregido"),
                "reporte_excel": resultado_aud.get("reporte_excel"),
                "duracion_humana": resultado_aud.get("duracion_humana"),
                "resumen": resultado_aud.get("resumen"),
            },
            "post_auditoria_2108_segura": resultado_post,
        }, indent=2, ensure_ascii=False))
        
    except Exception as e:
        import traceback
        logging.error(f"Error en el test: {e}")
        logging.error(traceback.format_exc())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta reacondicionamiento gigante")
    parser.add_argument("--modo", default="glosado", choices=["glosado", "reclamado", "auto"])
    parser.add_argument("--sin-post", action="store_true", help="Omitir post-auditoria 2108")
    args = parser.parse_args()
    run_test_gigante(args.modo, ejecutar_post=not args.sin_post)
