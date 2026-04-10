import os
import base64
import json
import logging
import io
import time
import re
import unicodedata
import pypdfium2 as pdfium
from typing import List, Dict, Optional
from openai import OpenAI
import httpx
import config

logger = logging.getLogger(__name__)

_client: Optional[OpenAI] = None

DIAN_SECTION_MARKERS = [
    "FACTURA ELECTRONICA DE VENTA",
    "REPRESENTACION GRAFICA",
    "DATOS DEL DOCUMENTO",
    "CODIGO UNICO DE FACTURA",
    "CUFE",
    "DATOS DEL EMISOR / VENDEDOR",
    "DATOS DEL ADQUIRIENTE / COMPRADOR",
]

def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if not config.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY no está configurada para el servicio OCR")
        http_client = httpx.Client(trust_env=False)
        _client = OpenAI(
            api_key=config.OPENAI_API_KEY,
            http_client=http_client
        )
    return _client


def _normalize_text(text: str) -> str:
    txt = str(text or "").upper()
    txt = unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode("ascii")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def _page_has_dian_section(page_text: str) -> bool:
    txt = _normalize_text(page_text)
    if not txt:
        return False
    hits = sum(1 for marker in DIAN_SECTION_MARKERS if _normalize_text(marker) in txt)
    return hits >= 3 and ("REPRESENTACION GRAFICA" in txt or "DATOS DEL DOCUMENTO" in txt)


def _determine_pages_to_process(pdf_path: str, max_pages: Optional[int] = None, stop_before_dian: bool = True) -> List[int]:
    if not os.path.exists(pdf_path):
        return []

    try:
        pdf = pdfium.PdfDocument(pdf_path)
        n_pages = len(pdf)
        upper = n_pages if max_pages is None else min(n_pages, max_pages)
        pages: List[int] = []

        for i in range(upper):
            if stop_before_dian:
                try:
                    page = pdf[i]
                    textpage = page.get_textpage()
                    page_text = textpage.get_text_bounded() or ""
                except Exception:
                    page_text = ""
                if _page_has_dian_section(page_text):
                    break
            pages.append(i)

        if not pages and upper > 0:
            pages = [0]
        return pages
    except Exception:
        return []


def convert_pdf_to_base64_images(pdf_path: str, max_pages: Optional[int] = None, stop_before_dian: bool = True) -> List[str]:
    """
    Convierte las páginas útiles del PDF a imágenes base64 para Vision,
    cortando antes de la sección DIAN/CUFE cuando se detecta.
    """
    if not os.path.exists(pdf_path):
        return []

    try:
        pdf = pdfium.PdfDocument(pdf_path)
        base64_images = []
        pages_to_process = _determine_pages_to_process(pdf_path, max_pages=max_pages, stop_before_dian=stop_before_dian)

        for i in pages_to_process:
            page = pdf[i]
            bitmap = page.render(scale=300 / 72)
            pil_image = bitmap.to_pil()

            buffered = io.BytesIO()
            pil_image.save(buffered, format="JPEG", quality=85)
            img_b64 = base64.b64encode(buffered.getvalue()).decode("utf-8")
            base64_images.append(img_b64)

        return base64_images
    except Exception as e:
        logger.error(f"Error convirtiendo PDF a imagen: {e}")
        return []


def extraer_texto_pdf(pdf_path: str, max_pages: Optional[int] = None, stop_before_dian: bool = True) -> str:
    """
    Extrae el texto plano de las páginas útiles del PDF.
    """
    if not os.path.exists(pdf_path):
        return ""
    try:
        pdf = pdfium.PdfDocument(pdf_path)
        extracted_text = ""
        pages_to_process = _determine_pages_to_process(pdf_path, max_pages=max_pages, stop_before_dian=stop_before_dian)

        for i in pages_to_process:
            page = pdf[i]
            textpage = page.get_textpage()
            text = textpage.get_text_bounded()
            if text:
                extracted_text += text + "\n"
        
        return extracted_text.strip()
    except Exception as e:
        logger.error(f"Error extrayendo texto del PDF: {e}")
        return ""

def extraer_datos_factura_vision(pdf_path: str) -> Dict:
    """
    Lee la factura físicamente y extrae detalles de servicios/materiales.
    Estrategia híbrida: usa texto útil más imágenes útiles, cortando antes de DIAN/CUFE.
    """
    texto_plano = extraer_texto_pdf(pdf_path, max_pages=None, stop_before_dian=True)
    imgs_b64 = convert_pdf_to_base64_images(pdf_path, max_pages=None, stop_before_dian=True)
    if not texto_plano and not imgs_b64:
        return {"error": "No se pudo procesar el PDF ni extraer texto o imagen útiles"}

    content = [
        {
            "type": "text",
            "text": "Extrae los datos clinico-facturables útiles de esta factura y limita la salida a la tabla de items o servicios cobrados antes de la sección DIAN o CUFE.",
        }
    ]
    if texto_plano:
        content.append({
            "type": "text",
            "text": f"TEXTO DIGITAL ÚTIL HASTA ANTES DE LA SECCIÓN DIAN/CUFE:\n\n{texto_plano}",
        })
    for b64 in imgs_b64:
        content.append({
            "type": "image_url",
            "image_url": {
                "url": f"data:image/jpeg;base64,{b64}",
                "detail": "high",
            }
        })

    cliente = _get_client()
    prompt_sistema = """Eres un experto en glosas y auditoría médica ADRES.
Tu objetivo es extraer SOLO la tabla de detalles útil de la factura de servicios de salud, ignorando la representación gráfica DIAN y metadatos tributarios.
Debes identificar:
1. Número de Factura.
2. Paciente.
3. TABLA DE ITEMS con objetos que tengan:
   - codigo
   - descripcion
   - cantidad
   - valor_unitario
   - valor_total
Responde EXCLUSIVAMENTE en formato JSON."""

    last_error = None
    for intento in range(1, 4):
        try:
            messages = [
                {"role": "system", "content": prompt_sistema},
                {"role": "user", "content": content}
            ]

            response = cliente.chat.completions.create(
                model=config.OPENAI_MODEL,
                messages=messages,
                response_format={"type": "json_object"},
                temperature=0.0
            )

            resultado = json.loads(response.choices[0].message.content)
            items = resultado.get("items") or resultado.get("TABLA_DE_ITEMS") or []
            if not isinstance(items, list):
                items = []
            resultado["items"] = items
            resultado["TABLA_DE_ITEMS"] = items
            return resultado
        except Exception as e:
            last_error = e
            logger.warning(f"Error en Vision/Text OCR intento {intento}/3: {e}")
            if intento < 3:
                time.sleep(1)

    logger.error(f"Error en Vision/Text OCR: {last_error}")
    return {"error": str(last_error)}

def buscar_pdf_factura(directorio: str, numero_factura: str) -> Optional[str]:
    """
    Busca un archivo PDF que contenga el número de factura en su nombre.
    """
    if not directorio or not os.path.isdir(directorio):
        return None
        
    num_limpio = str(numero_factura).strip().upper()
    
    for f in os.listdir(directorio):
        if f.lower().endswith(".pdf"):
            if num_limpio in f.upper():
                return os.path.join(directorio, f)
    return None
