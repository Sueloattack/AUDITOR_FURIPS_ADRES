"""
Lector del archivo Excel de glosas ADRES.
Detecta automáticamente las columnas de número de factura,
código de glosa y texto de descripción/anotación.
"""
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional
import re


@dataclass
class Glosa:
    factura: str
    codigo_glosa: str
    descripcion: str
    fila_excel: int = 0
    datos_extra: dict = field(default_factory=dict)

    def __str__(self):
        return f"Glosa({self.factura}, {self.codigo_glosa})"


# Patrones para detectar columnas automáticamente (ordenados por prioridad)
_PATRONES_FACTURA = [r"factura", r"n[úu]mero.*cuenta", r"cuenta.*cobro", r"num.*fact"]
_PATRONES_CODIGO  = [r"c[oó]digo.*glosa", r"glosa.*c[oó]digo", r"cod.*glosa", r"tipo.*glosa"]
_PATRONES_DESC    = [r"anotaci[oó]n", r"observaci[oó]n", r"texto.*glosa", r"descripci[oó]n.*glosa", r"motivo"]


def _encontrar_columna(df: pd.DataFrame, patrones: List[str]) -> Optional[str]:
    """Busca la primera columna cuyo nombre coincida con alguno de los patrones (en orden)."""
    for patron in patrones:
        for col in df.columns:
            if re.search(patron, str(col), re.IGNORECASE):
                return col
    return None


def leer_excel_glosas(filepath: str) -> List[Glosa]:
    """
    Lee el Excel de glosas y retorna lista de objetos Glosa.
    Detecta las columnas de factura, código y descripción automáticamente.

    Raises:
        ValueError: si no se pueden identificar las columnas necesarias.
    """
    df = pd.read_excel(filepath, dtype=str).fillna("")

    col_factura = _encontrar_columna(df, _PATRONES_FACTURA)
    col_codigo  = _encontrar_columna(df, _PATRONES_CODIGO)
    col_desc    = _encontrar_columna(df, _PATRONES_DESC)
    col_tipo    = _encontrar_columna(df, [r"tipo.*elemento", r"elemento"])
    
    # Columna secundaria por si el código viene incrustado en "Descripción Glosa" pero usamos "Anotación" para el texto
    col_desc_secun = _encontrar_columna(df, [r"descripci[oó]n.*glosa", r"texto.*glosa"])

    if not col_factura:
        raise ValueError(
            f"No se encontró columna de número de factura. "
            f"Columnas disponibles: {list(df.columns)}"
        )
    if not col_desc:
        raise ValueError(
            f"No se encontró columna de descripción/anotación. "
            f"Columnas disponibles: {list(df.columns)}"
        )

    glosas = []
    for idx, row in df.iterrows():
        factura = str(row[col_factura]).strip()
        if not factura or factura.lower() in ("nan", ""):
            continue

        desc = str(row[col_desc]).strip() if col_desc else ""
        tipo_elem = str(row[col_tipo]).strip() if col_tipo else ""
        
        # Lógica para extraer código:
        # 1. De la columna código dedicada
        # 2. De la columna descripción principal (Anotación)
        # 3. De la columna descripción secundaria (Glosa) - aquí es donde suele venir "2108- "
        codigo = str(row[col_codigo]).strip() if col_codigo else ""
        
        if not codigo or codigo.lower() in ("nan", ""):
            codigo = _extraer_codigo_de_desc(desc)
            if not codigo and col_desc_secun:
                codigo = _extraer_codigo_de_desc(str(row[col_desc_secun]).strip())

        # FILTRO ESTRICTO: Solo procesar código 2108 y Tipo Elemento == "Procedimientos"
        if codigo != "2108" or tipo_elem.lower() != "procedimientos":
            continue

        glosas.append(Glosa(
            factura      = factura,
            codigo_glosa = codigo,
            descripcion  = desc,
            fila_excel   = int(idx) + 2,  # +2 porque Excel empieza en 1 y hay header
            datos_extra  = {"tipo_elemento": tipo_elem}
        ))

    return glosas


def _extraer_codigo_de_desc(texto: str) -> str:
    """Intenta extraer el código de glosa del texto si no hay columna dedicada."""
    match = re.search(r"\b(21\d{2}|22\d{2})\b", texto)
    return match.group(1) if match else ""
