"""
Búsqueda en FURIPS 1 — Paso 2.2.
Localiza la línea de una factura y extrae el año de la fecha de egreso
para saber qué tabla tarifaria SQL consultar.
"""
from typing import Optional, Tuple
from services.parser import parsear_furips, get_campo
from schemas import furips1_schema as f1
import config


def buscar_factura_furips1(
    filepath: str, numero_factura: str
) -> Tuple[Optional[str], Optional[list]]:
    """
    Busca una factura en el archivo FURIPS 1.

    Args:
        filepath: Ruta al FURIPS1.txt
        numero_factura: El número de factura a buscar

    Returns:
        Tuple (año_egreso, fila_completa) si se encuentra,
        o (None, None) si no se encuentra.
    """
    filas = parsear_furips(filepath, f1.NUM_COLUMNAS)
    if filas is None:
        return None, None

    numero_factura = numero_factura.strip()

    for fila in filas:
        factura_en_fila = get_campo(fila, f1.IDX_FACTURA)
        if factura_en_fila == numero_factura:
            fecha_egreso = get_campo(fila, f1.IDX_FECHA_EGRESO)
            año = f1.extraer_año_egreso(fecha_egreso)
            return año, fila

    return None, None


def extraer_datos_furips1(fila: list) -> dict:
    """
    Extrae un diccionario con los datos relevantes de una fila de FURIPS 1.
    """
    if not fila:
        return {}
    return {
        "numero_factura": get_campo(fila, f1.IDX_FACTURA),
        "fecha_egreso":   get_campo(fila, f1.IDX_FECHA_EGRESO),
        "año_egreso":     f1.extraer_año_egreso(get_campo(fila, f1.IDX_FECHA_EGRESO)),
    }
