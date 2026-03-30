import os
import sys

# Forzar encoding UTF-8 para evitar errores de charmap en Windows
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from pipeline import AuditorPipeline

def test_juanito():
    ruta_excel   = "testjuanito.xlsx"
    ruta_furips1 = "FURIPS1_123 - copia - copia.txt"
    ruta_furips2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir   = "outputs/test_juanito"

    print("--- Iniciando prueba de Normalizacion Universal (Versión UTF-8) ---")

    def log_fn(msg, nivel="INFO"):
        print(f"[{nivel}] {msg}")

    pipeline = AuditorPipeline(logger_cb=log_fn)
    
    try:
        resultado = pipeline.ejecutar(
            ruta_excel   = os.path.abspath(ruta_excel),
            ruta_furips1 = os.path.abspath(ruta_furips1),
            ruta_furips2 = os.path.abspath(ruta_furips2),
            salida_dir   = os.path.abspath(salida_dir),
            job_id       = "test_full_v2"
        )
        print("\n--- Auditoria completada con exito ---")
    except Exception as e:
        print(f"\n[ERROR] Fallo en la ejecucion: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_juanito()
