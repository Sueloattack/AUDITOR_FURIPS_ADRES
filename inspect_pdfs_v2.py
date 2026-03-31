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

pdfs = [
    r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\Pruebas\730010082601_FECR335839_FACTURA.pdf",
    r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\Pruebas\730010082601_FECR332243_FACTURA.pdf"
]

for pdf in pdfs:
    print(f"--- Content of {os.path.basename(pdf)} ---")
    print(extract_text(pdf))
    print("\n" + "="*50 + "\n")
