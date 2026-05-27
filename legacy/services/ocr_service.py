import os
import base64
import json
import logging
import io
import time
import pypdfium2 as pdfium
from PIL import Image
from typing import List, Dict, Optional
from openai import OpenAI
import httpx
import config

logger = logging.getLogger(__name__)

_client: Optional[OpenAI] = None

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

def convert_pdf_to_base64_images(pdf_path: str, max_pages: int = 1) -> List[str]:
    """
    Convierte las primeras N páginas de un PDF a imágenes base64 para enviarlas a Vision.
    Optimizado para documentos digitales mediante pypdfium2.
    """
    if not os.path.exists(pdf_path):
        return []

    try:
        pdf = pdfium.PdfDocument(pdf_path)
        base64_images = []
        
        n_pages = len(pdf)
        pages_to_process = min(n_pages, max_pages)

        for i in range(pages_to_process):
            page = pdf[i]
            # Renderizar a 300 DPI para alta precisión en tablas
            bitmap = page.render(scale=300 / 72)
            pil_image = bitmap.to_pil()
            
            # Comprimir ligeramente para no exceder límites de API
            buffered = io.BytesIO()
            pil_image.save(buffered, format="JPEG", quality=85)
            img_b64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
            base64_images.append(img_b64)
            
        return base64_images
    except Exception as e:
        logger.error(f"Error convirtiendo PDF a imagen: {e}")
        return []

def extraer_texto_pdf(pdf_path: str, max_pages: int = 1) -> str:
    """
    Extrae el texto plano de las primeras N páginas del PDF.
    """
    if not os.path.exists(pdf_path):
        return ""
    try:
        pdf = pdfium.PdfDocument(pdf_path)
        extracted_text = ""
        n_pages = len(pdf)
        pages_to_process = min(n_pages, max_pages)

        for i in range(pages_to_process):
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
    Estrategia Híbrida: Intenta texto primero; si falla, usa Vision.
    """
    # 1. Intentar extracción de texto plano (Económico)
    texto_plano = extraer_texto_pdf(pdf_path, max_pages=1)
    modo_vision = False
    
    if len(texto_plano) > 100:
        logger.info(f"  [OCR] Texto digital detectado ({len(texto_plano)} caracteres). Usando modo Texto.")
        content = [
            {"type": "text", "text": f"Extrae los datos de este texto de factura digital:\n\n{texto_plano}"},
        ]
    else:
        logger.info("  [OCR] No se detectó texto digital suficiente. Usando modo Vision (Imagen).")
        modo_vision = True
        imgs_b64 = convert_pdf_to_base64_images(pdf_path, max_pages=1)
        if not imgs_b64:
            return {"error": "No se pudo procesar el PDF ni extraer imágenes"}
        
        content = [
            {"type": "text", "text": "Extrae los datos de esta factura (imagen):"},
        ]
        for b64 in imgs_b64:
            content.append({
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{b64}",
                    "detail": "low" if len(texto_plano) < 10 else "high" # Ajuste dinámico opcional
                }
            })

    cliente = _get_client()
    
    # Prompt especializado para facturas de Salud / FoxPro
    prompt_sistema = """Eres un experto en glosas y auditoría médica ADRES.
Tu objetivo es extraer la TABLA DE DETALLES de una factura de servicios de salud.
Debes identificar:
1. Número de Factura (ej: COEX-20867).
2. Paciente.
3. TABLA DE ITEMS: Extrae una lista de objetos con:
   - "codigo": Código reportado (ej: 39202 o CUPS).
   - "descripcion": Nombre del procedimiento o material.
   - "cantidad": Número de unidades.
   - "valor_unitario": Precio por unidad.
   - "valor_total": Total del ítem.

Responde EXCLUSIVAMENTE en formato JSON."""

    last_error = None
    for intento in range(1, 4):
        try:
            messages = [
                {"role": "system", "content": prompt_sistema},
                {"role": "user", "content": content}
            ]

            response = cliente.chat.completions.create(
                model=config.OPENAI_MODEL, # Dinámico desde .env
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
