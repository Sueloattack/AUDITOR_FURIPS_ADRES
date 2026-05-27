import pypdfium2 as pdfium
import os
import sys

def extract_text(pdf_path):
    if not os.path.exists(pdf_path):
        return f"File {pdf_path} not found"
    try:
        pdf = pdfium.PdfDocument(pdf_path)
        text = ""
        for page in pdf:
            textpage = page.get_textpage()
            text += textpage.get_text_bounded()
        return text
    except Exception as e:
        return f"Error: {e}"

pdf1 = r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\Pruebas\730010082601_FECR334719_FACTURA.pdf"
pdf2 = r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\Pruebas\730010082601_FECR289791_FACTURA.pdf"

print(f"--- Content of {os.path.basename(pdf1)} ---")
print(extract_text(pdf1))
print("\n" + "="*50 + "\n")
print(f"--- Content of {os.path.basename(pdf2)} ---")
print(extract_text(pdf2))
