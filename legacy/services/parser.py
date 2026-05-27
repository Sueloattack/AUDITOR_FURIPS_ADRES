"""
Lector robusto de archivos FURIPS (CSV con separador coma).
Maneja:
 - Líneas con número irregular de columnas (padding / truncado)
 - Codificaciones mixtas (utf-8 → latin-1 fallback)
 - Comillas en campos (csv estándar)
 - Líneas completamente vacías (ignoradas)
"""
import csv
import os
from typing import List, Optional


def parsear_furips(filepath: str, num_columnas: int) -> Optional[List[List[str]]]:
    """
    Lee un archivo FURIPS y retorna lista de filas normalizadas.
    Cada fila tiene exactamente `num_columnas` elementos (string).
    Las filas vacías son ignoradas.

    Args:
        filepath: Ruta al archivo .txt
        num_columnas: Número de columnas esperadas (102 para F1, 9 para F2)

    Returns:
        Lista de listas de strings, o None si el archivo no existe o tiene error fatal.
    """
    if not os.path.isfile(filepath):
        return None

    rows = _leer_csv(filepath, num_columnas, "utf-8")
    if rows is None:
        rows = _leer_csv(filepath, num_columnas, "latin-1")
    return rows


def _leer_csv(filepath: str, num_columnas: int, encoding: str) -> Optional[List[List[str]]]:
    try:
        rows = []
        with open(filepath, "r", encoding=encoding, errors="replace", newline="") as f:
            reader = csv.reader(f, delimiter=",", quotechar='"', skipinitialspace=False)
            for fila in reader:
                # Ignorar líneas completamente vacías
                if not fila or all(c.strip() == "" for c in fila):
                    continue
                # Normalizar longitud
                if len(fila) < num_columnas:
                    fila.extend([""] * (num_columnas - len(fila)))
                elif len(fila) > num_columnas:
                    fila = fila[:num_columnas]
                rows.append(fila)
        return rows
    except Exception:
        return None


def guardar_furips(rows: List[List[str]], filepath: str) -> None:
    """Guarda la lista de filas como CSV con separador coma."""
    with open(filepath, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL)
        for fila in rows:
            writer.writerow(fila)


def get_campo(fila: List[str], idx: int, default: str = "") -> str:
    """Acceso seguro a un campo de la fila por índice."""
    try:
        return fila[idx].strip()
    except IndexError:
        return default
