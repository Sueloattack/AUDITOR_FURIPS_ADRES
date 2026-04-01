import config
from services.ocr_service import _get_client
import os

def test_config():
    print(f"DEBUG: OPENAI_MODEL en config: {config.OPENAI_MODEL}")
    if config.OPENAI_MODEL == "gpt-5.4-mini":
        print("✓ El modelo se carga correctamente desde .env")
    else:
        print("✗ El modelo NO se carga correctamente")

def test_ocr_logic():
    from services.ocr_service import extraer_texto_pdf
    pdf_sample = os.path.join("Pruebas", "730010082601_FECR277821_FACTURA.pdf")
    if os.path.exists(pdf_sample):
        texto = extraer_texto_pdf(pdf_sample)
        print(f"✓ Extracción de texto exitosa: {len(texto)} caracteres")
    else:
        print("⚠ No se encontró el PDF de prueba para OCR")

if __name__ == "__main__":
    print("=== INICIANDO PRUEBA DE VALIDACIÓN ===")
    test_config()
    test_ocr_logic()
    print("=== PRUEBA FINALIZADA ===")
