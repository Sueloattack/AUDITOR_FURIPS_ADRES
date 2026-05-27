import os
import pypdfium2 as pdfium
import time

def extract_text(pdf_path):
    try:
        pdf = pdfium.PdfDocument(pdf_path)
        text = ""
        # Solo la primera página para comparar con el max_pages=1 de Vision
        page = pdf[0]
        textpage = page.get_textpage()
        text = textpage.get_text_bounded()
        return text.strip()
    except Exception as e:
        return f"Error: {e}"

def main():
    # Obtener la ruta absoluta de la carpeta Pruebas (un nivel arriba de scripts/)
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pruebas_dir = os.path.join(base_dir, "Pruebas")
    
    files = [
        "730010082601_FECR277821_FACTURA.pdf"
        #"730010082601_FECR280550_FACTURA.pdf",
       # "730010082601_FECR280612_FACTURA.pdf",
       # "730010082601_FECR281196_FACTURA.pdf",
        #"730010082601_FECR281849_FACTURA.pdf"
    ]
    
    print("=== COMPARATIVA DE MÉTODOS DE EXTRACCIÓN (SIN IA) ===")
    print(f"{'Archivo':<40} | {'Texto Detec.':<15} | {'Caracteres':<10}")
    print("-" * 75)
    
    for f in files:
        path = os.path.join(pruebas_dir, f)
        if not os.path.exists(path):
            print(f"{f:<40} | {'NO ENCONTRADO':<15} | {'0':<10}")
            continue
            
        text = extract_text(path)
        status = "ÉXITO" if len(text) > 50 else "POCO TEXTO"
        if "Error" in text:
            status = "ERROR"
            
        print(f"{f:<40} | {status:<15} | {len(text):<10}")
        if len(text) > 50:
            #print(f"   [Muestra]: {text[:100].replace('\\n', ' ')}...")
            print("\n--- TEXTO COMPLETO ---")
            print(text)
            print("--- FIN DEL TEXTO ---\n")

    print("\n--- ANÁLISIS DE COSTO ESTIMADO ---")
    print("Método Actual (Vision High Detail): ~1105 tokens por página.")
    print("Método Nuevo (Texto Directo): ~200-500 tokens (Solo tokens de entrada de texto).")
    print("Ahorro estimado en modelos mini: >90% en facturas digitales.")

if __name__ == "__main__":
    main()
