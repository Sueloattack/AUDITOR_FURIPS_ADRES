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
_PATRONES_CANT_RECLAM = [r"cantidad.*reclam", r"reclam.*cantidad", r"cant.*reclam"]
_PATRONES_VLR_RECLAM  = [r"valor.*reclam", r"reclam.*valor", r"vlr.*reclam"]
_PATRONES_CANT_APROB  = [r"cantidad.*aprob", r"aprob.*cantidad", r"cant.*aprob"]
_PATRONES_VLR_APROB   = [r"valor.*aprob", r"aprob.*valor", r"vlr.*aprob"]
_PATRONES_VLR_GLOSA   = [r"valor.*glos", r"glos.*valor", r"vlr.*glos"]
_PATRONES_CONSEC_ITEM = [r"consecutivo.*item", r"item.*consecutivo"]


def _encontrar_columna(df: pd.DataFrame, patrones: List[str]) -> Optional[str]:
    """Busca la primera columna cuyo nombre coincida con alguno de los patrones (en orden)."""
    for patron in patrones:
        for col in df.columns:
            if re.search(patron, str(col), re.IGNORECASE):
                return col
    return None


def _normalizar_entero(valor) -> int:
    """Convierte valores numéricos de Excel a entero robusto (sin decimales)."""
    if valor is None:
        return 0
    texto = str(valor).strip()
    if not texto or texto.lower() in {"nan", "none"}:
        return 0

    limpio = texto.replace("$", "").replace(" ", "")
    # Si hay ambos separadores, decide por el último como decimal.
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        # Usualmente miles en formato ES, pero soporta decimal simple.
        partes = limpio.split(",")
        if len(partes[-1]) <= 2:
            limpio = limpio.replace(",", ".")
        else:
            limpio = limpio.replace(",", "")

    try:
        return int(round(float(limpio)))
    except Exception:
        solo_digitos = "".join(ch for ch in limpio if ch.isdigit())
        return int(solo_digitos) if solo_digitos else 0


def _normalizar_consecutivo_item(valor):
    """Normaliza el Consecutivo Item de Hoja1 a int o None (vacío)."""
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto or texto.lower() in {"nan", "none"}:
        return None
    try:
        return int(round(float(texto)))
    except Exception:
        return None


def leer_excel_glosas(
    filepath: str,
    solo_quirurgicas_2108: bool = True,
    sheet_name=0,
) -> List[Glosa]:
    """
    Lee el Excel de glosas y retorna lista de objetos Glosa.
    Detecta las columnas de factura, código y descripción automáticamente.

    Raises:
        ValueError: si no se pueden identificar las columnas necesarias.
    """
    df = pd.read_excel(filepath, sheet_name=sheet_name, dtype=str).fillna("")

    col_factura = _encontrar_columna(df, _PATRONES_FACTURA)
    col_codigo  = _encontrar_columna(df, _PATRONES_CODIGO)
    col_desc    = _encontrar_columna(df, _PATRONES_DESC)
    col_tipo    = _encontrar_columna(df, [r"tipo.*elemento", r"elemento"])
    col_cod_elem = _encontrar_columna(df, [r"cod.*elemento", r"codigo.*elemento"])
    col_desc_elem = _encontrar_columna(df, [r"descripci[oó]n.*elemento"])
    col_cant_reclam = _encontrar_columna(df, _PATRONES_CANT_RECLAM)
    col_vlr_reclam = _encontrar_columna(df, _PATRONES_VLR_RECLAM)
    col_cant_aprob = _encontrar_columna(df, _PATRONES_CANT_APROB)
    col_vlr_aprob = _encontrar_columna(df, _PATRONES_VLR_APROB)
    col_vlr_glosa = _encontrar_columna(df, _PATRONES_VLR_GLOSA)
    col_consec_item = _encontrar_columna(df, _PATRONES_CONSEC_ITEM)
    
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

        # Filtro legado del pipeline de auditoría quirúrgica.
        # Para reacondicionamiento global se llama con solo_quirurgicas_2108=False.
        if solo_quirurgicas_2108 and (codigo != "2108" or tipo_elem.lower() != "procedimientos"):
            continue

        glosas.append(Glosa(
            factura      = factura,
            codigo_glosa = codigo,
            descripcion  = desc,
            fila_excel   = int(idx) + 2,  # +2 porque Excel empieza en 1 y hay header
            datos_extra  = {
                "tipo_elemento": tipo_elem,
                "codigo_elemento": str(row[col_cod_elem]).strip() if col_cod_elem else "",
                "descripcion_elemento": str(row[col_desc_elem]).strip() if col_desc_elem else "",
                "cantidad_reclamada": _normalizar_entero(row[col_cant_reclam]) if col_cant_reclam else 0,
                "valor_reclamado": _normalizar_entero(row[col_vlr_reclam]) if col_vlr_reclam else 0,
                "cantidad_aprobada": _normalizar_entero(row[col_cant_aprob]) if col_cant_aprob else 0,
                "valor_aprobado": _normalizar_entero(row[col_vlr_aprob]) if col_vlr_aprob else 0,
                "valor_glosado": _normalizar_entero(row[col_vlr_glosa]) if col_vlr_glosa else 0,
                "consecutivo_item": _normalizar_consecutivo_item(row[col_consec_item]) if col_consec_item else None,
            }
        ))

    return glosas


def _extraer_codigo_de_desc(texto: str) -> str:
    """Intenta extraer el código de glosa del texto si no hay columna dedicada."""
    match = re.search(r"\b(21\d{2}|22\d{2})\b", texto)
    return match.group(1) if match else ""


def leer_excel_resumen_facturas(
    filepath: str,
    sheet_name: str = "Hoja2",
) -> dict:
    """
    Lee la hoja consolidada sin duplicados por factura (Hoja2) y retorna
    un resumen por factura con valores reclamado/aprobado/glosado.

    Retorna:
      {
        "FACTURA": {
          "valor_reclamado": int,
          "valor_aprobado": int,
          "valor_glosado": int,
        },
      }
    """
    df = pd.read_excel(filepath, sheet_name=sheet_name, dtype=str).fillna("")

    col_factura = _encontrar_columna(df, [r"n[úu]mero.*factura", r"factura"])
    col_vlr_reclam = _encontrar_columna(df, _PATRONES_VLR_RECLAM)
    col_vlr_aprob = _encontrar_columna(df, _PATRONES_VLR_APROB)
    col_vlr_glosa = _encontrar_columna(df, _PATRONES_VLR_GLOSA)

    if not col_factura:
        raise ValueError(
            f"No se encontró columna de factura en hoja '{sheet_name}'. "
            f"Columnas disponibles: {list(df.columns)}"
        )

    resumen = {}
    for _, row in df.iterrows():
        factura = str(row[col_factura]).strip()
        if not factura or factura.lower() in ("nan", ""):
            continue

        # Hoja2 no trae duplicados por factura. Si llegaran a venir, mantenemos el máximo no-cero.
        val_reclam = _normalizar_entero(row[col_vlr_reclam]) if col_vlr_reclam else 0
        val_aprob = _normalizar_entero(row[col_vlr_aprob]) if col_vlr_aprob else 0
        val_glosa = _normalizar_entero(row[col_vlr_glosa]) if col_vlr_glosa else 0

        if factura not in resumen:
            resumen[factura] = {
                "valor_reclamado": val_reclam,
                "valor_aprobado": val_aprob,
                "valor_glosado": val_glosa,
            }
        else:
            resumen[factura]["valor_reclamado"] = max(resumen[factura]["valor_reclamado"], val_reclam)
            resumen[factura]["valor_aprobado"] = max(resumen[factura]["valor_aprobado"], val_aprob)
            resumen[factura]["valor_glosado"] = max(resumen[factura]["valor_glosado"], val_glosa)

    return resumen
