import os
import json
import logging
import sys
from datetime import datetime

# Asegurar que el directorio raíz está en el path (independiente del CWD)
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)   # CWD = raíz del proyecto para que los paths relativos funcionen

import config
from pipeline import AuditorPipeline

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

def run_test_gigante():
    print("--- Iniciando Prueba Gigante ---")
    
    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir = os.path.join(config.OUTPUT_DIR, "test_gigante")
    
    invoice_dir = os.path.join(os.getcwd(), "Pruebas")
    job_id = "test_gigante"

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
    run_test_gigante()
