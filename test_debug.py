import os
import sys
from pipeline import AuditorPipeline

def test_juanito():
    ruta_excel   = "testjuanito.xlsx"
    ruta_furips1 = "FURIPS1_123 - copia - copia.txt"
    ruta_furips2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir   = "outputs/test_juanito"

    print(f"--- Iniciando prueba de Normalización Universal (DEBUG) ---")

    def log_fn(msg, nivel="INFO"):
        print(f"[{nivel}] {msg}")

    pipeline = AuditorPipeline(logger_cb=log_fn)
    
    # Sobrecargar el metodo de log para ver mas detalle de IA
    pipeline.ejecutar(
        ruta_excel   = os.path.abspath(ruta_excel),
        ruta_furips1 = os.path.abspath(ruta_furips1),
        ruta_furips2 = os.path.abspath(ruta_furips2),
        salida_dir   = os.path.abspath(salida_dir),
        job_id       = "test_debug"
    )

if __name__ == "__main__":
    test_juanito()
