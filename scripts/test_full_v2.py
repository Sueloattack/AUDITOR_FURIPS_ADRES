import os
import json
import logging
import sys
from datetime import datetime

# Asegurar que el directorio raíz está en el path
sys.path.append(os.getcwd())

import config
from pipeline import AuditorPipeline

# Configurar logging para ver todo el detalle
logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler('test_full_v2.log', mode='w', encoding='utf-8')
    ]
)

def run_test_full():
    print("--- Iniciando Prueba Integral con Facturas PDF ---")
    
    # Rutas de los archivos reales
    ruta_excel = "testjuanito.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir = os.path.join(config.OUTPUT_DIR, "test_juanito")
    
    # Directorio de facturas es la carpeta Pruebas
    base_dir = os.getcwd()
    invoice_dir = os.path.join(base_dir, "Pruebas")
    job_id = "test_full_v2"

    pipeline = AuditorPipeline(logger_cb=lambda msg, lvl: logging.info(msg))
    
    try:
        resultado = pipeline.ejecutar(
            ruta_excel=ruta_excel,
            ruta_furips1=ruta_f1,
            ruta_furips2=ruta_f2,
            salida_dir=salida_dir,
            job_id=job_id,
            invoice_dir=invoice_dir
        )
        
        print("\n--- Auditoría completada con éxito ---")
        print(f"Resultados en: {salida_dir}")
        print(json.dumps(resultado.get("resumen"), indent=2))
        
    except Exception as e:
        import traceback
        logging.error(f"Error en el test: {e}")
        logging.error(traceback.format_exc())

if __name__ == "__main__":
    run_test_full()
