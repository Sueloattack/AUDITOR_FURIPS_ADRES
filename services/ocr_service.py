import os
import base64
import json
import logging
import io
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

def extraer_datos_factura_vision(pdf_path: str) -> Dict:
    """
    Lee la factura físicamente usando GPT-4o Vision y extrae detalles de servicios/materiales.
    """
    imgs_b64 = convert_pdf_to_base64_images(pdf_path, max_pages=1) # Usualmente la pág 1 tiene todo
    if not imgs_b64:
        return {"error": "No se pudo procesar el PDF"}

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

    try:
        messages = [
            {"role": "system", "content": prompt_sistema},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extrae los datos de esta factura digital:"},
                ]
            }
        ]
        
        # Añadir las imágenes al prompt
        for b64 in imgs_b64:
            messages[1]["content"].append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
            })

        response = cliente.chat.completions.create(
            model="gpt-4o", # Forzamos el uso de Vision de alto nivel
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0.0
        )

        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Error en Vision OCR: {e}")
        return {"error": str(e)}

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
