import os
import json
import logging
import sys

# Asegurar que el directorio raíz está en el path
sys.path.append(os.getcwd())

from services.ocr_service import extraer_datos_factura_vision
from services.ai_extractor import extraer_codigos_con_ia
from services.glosa_router import get_config_glosa

logging.basicConfig(level=logging.INFO)

def test_ocr_extraction():
    pdf_path = "730010082602_COEX20867_FACTURA.pdf"
    if not os.path.exists(pdf_path):
        print(f"Error: No se encontró el archivo {pdf_path}")
        return

    print(f"--- Probando OCR Vision en {pdf_path} ---")
    datos_ocr = extraer_datos_factura_vision(pdf_path)
    
    print("\n[RESULTADO OCR]")
    print(json.dumps(datos_ocr, indent=2))
    
    # Simular un prompt enriquecido como el del pipeline
    texto_glosa = "SE GLOSA EL VALOR DEL MATERIAL DE SUTURA YA QUE NO COINCIDE CON EL SOPORTE FISICO."
    medio_magnetico = "- CÓDIGO: 39304 | DESC: MATERIALES | VALOR: 100000"
    
    contexto = (
        f"TEXTO GLOSA:\n{texto_glosa}\n\n"
        f"MEDIO MAGNÉTICO (Líneas Facturadas):\n{medio_magnetico}\n\n"
        f"FACTURA FÍSICA (Extraído vía OCR Vision):\n{json.dumps(datos_ocr, indent=2)}"
    )
    
    print("\n--- Enviando a IA Auditor para Reconciliación ---")
    config_2108 = get_config_glosa("2108")
    resultado = extraer_codigos_con_ia(contexto, config_2108)
    
    print("\n[DECISIÓN IA]")
    print(json.dumps(resultado, indent=2))

if __name__ == "__main__":
    test_ocr_extraction()
