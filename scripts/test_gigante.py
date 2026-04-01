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
from services.furips_reacondicionador import reacondicionar_desde_excel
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

def run_test_gigante(modo_target: str = "glosado"):
    print("--- Iniciando Reacondicionamiento Gigante ---")
    print(f"--- Modo target: {modo_target} ---")
    
    ruta_excel = "testjuanito2.xlsx"
    ruta_f1 = "FURIPS1_123 - copia - copia.txt"
    ruta_f2 = "FURIPS2_123 - copia - copia.txt"
    salida_dir = os.path.join(config.OUTPUT_DIR, "test_gigante")
    
    invoice_dir = os.path.join(os.getcwd(), "Pruebas")
    job_id = "test_gigante"

    try:
        resultado = reacondicionar_desde_excel(
            ruta_excel=ruta_excel,
            ruta_furips1=ruta_f1,
            ruta_furips2=ruta_f2,
            salida_dir=salida_dir,
            job_id=job_id,
            modo_target=modo_target,
            logger_cb=lambda msg, lvl: logging.info(msg),
        )

        print("\n--- Reacondicionamiento completado con éxito ---")
        print(f"Resultados en: {salida_dir}")
        print(json.dumps(resultado.get("resumen_control"), indent=2))

        ruta_f2_reac = resultado.get("furips2_reacondicionado")
        filas = parsear_furips(ruta_f2_reac, f2.NUM_COLUMNAS) or []

        # Debug solicitado: revisar 3 facturas con lineas reales en FURIPS2 y verificar items.
        facturas_dbg = []
        for item in (resultado.get("resumen_facturas") or []):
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
        
    except Exception as e:
        import traceback
        logging.error(f"Error en el test: {e}")
        logging.error(traceback.format_exc())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta reacondicionamiento gigante")
    parser.add_argument("--modo", default="glosado", choices=["glosado", "reclamado", "auto"])
    args = parser.parse_args()
    run_test_gigante(args.modo)
