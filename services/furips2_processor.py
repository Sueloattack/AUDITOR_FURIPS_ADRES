"""
Procesador de FURIPS 2 — Paso 2.4.
Filtra las líneas de una factura específica y determina
el porcentaje de liquidación comparando con las tarifas SQL.
"""
from typing import List, Dict, Optional, Tuple, Any
from services.parser import parsear_furips, get_campo
from schemas import furips2_schema as f2
import config


def filtrar_lineas_factura(filepath: str, numero_factura: str) -> List[List[str]]:
    """
    Retorna todas las líneas del FURIPS 2 que pertenezcan a la factura indicada.
    (campo[0] == numero_factura)
    """
    filas = parsear_furips(filepath, f2.NUM_COLUMNAS)
    if not filas:
        return []
    numero_factura = numero_factura.strip()
    return [f for f in filas if get_campo(f, f2.IDX_FACTURA) == numero_factura]


def detectar_porcentaje(
    valor_cobrado: int,
    datos_tarifa: Optional[Dict],
    prefijo: str = "especialista"
) -> Tuple[int, str]:
    """
    Compara el valor cobrado contra las tarifas 100, 75 y 50 de la base de datos.
    Por defecto compara contra el componente 'especialista' para mayor precisión.
    """
    if not datos_tarifa:
        return 100, "Sin datos tarifarios — se asume 100%"

    def _safe_int(val) -> int:
        try:
            return int(float(str(val or 0).replace(",", ".")))
        except Exception:
            return 0

    # Usar el componente solicitado (ej. especialista_100) para la comparación
    v100 = _safe_int(datos_tarifa.get(f"{prefijo}_100", 0))
    v75  = _safe_int(datos_tarifa.get(f"{prefijo}_75",  0))
    v50  = _safe_int(datos_tarifa.get(f"{prefijo}_50",  0))

    # Tolerancia del 5% para diferencias de redondeo
    tolerancia = 0.05

    def _cerca(a: int, b: int) -> bool:
        if b <= 0:
            return a == 0
        return abs(a - b) / b <= tolerancia

    if _cerca(valor_cobrado, v100):
        return 100, f"100% detectado (ref: {v100:,})"
    if _cerca(valor_cobrado, v75):
        return 75, f"75% detectado (ref: {v75:,})"
    if _cerca(valor_cobrado, v50):
        return 50, f"50% detectado (ref: {v50:,})"

    # No coincide exactamente — usar el más cercano
    diferencias = [(abs(valor_cobrado - v100), 100, v100),
                   (abs(valor_cobrado - v75),  75,  v75),
                   (abs(valor_cobrado - v50),  50,  v50)]
    diferencias = [(d, p, v) for d, p, v in diferencias if v > 0]
    
    if diferencias:
        _, pct, tarifa = min(diferencias, key=lambda x: x[0])
        return pct, f"Aproximado a {pct}% (ref: {tarifa:,}, cobrado: {valor_cobrado:,})"

    return 100, f"Porcentaje indeterminado — se asume 100% (cobrado: {valor_cobrado:,})"
