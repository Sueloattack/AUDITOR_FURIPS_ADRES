"""
Conector a la base de datos MySQL (schema: 441).
Provee consultas para:
  - Tabla `honorarios`:  código SOAT → grupo quirúrgico + códigos relacionados
  - Tabla `Tarifas_{año}`: código → valores al 100%, 75%, 50%
"""
import pymysql
import pymysql.cursors
from typing import Optional, Dict, Any
import config


def _conexion_label() -> str:
    return f"host={config.DB_HOST} port={config.DB_PORT} db={config.DB_NAME} user={config.DB_USER}"


def _db_error_message(contexto: str, error: Exception) -> str:
    return f"{contexto} ({_conexion_label()}): {error}"


def _get_connection():
    """Crea y retorna una conexión MySQL."""
    return pymysql.connect(
        host     = config.DB_HOST,
        user     = config.DB_USER,
        password = config.DB_PASSWORD,
        database = config.DB_NAME,
        port     = config.DB_PORT,
        connect_timeout = 10,
        charset  = "utf8mb4",
        cursorclass = pymysql.cursors.DictCursor
    )


def probar_conexion() -> Dict[str, Any]:
    """Prueba la conexión a la DB y retorna {ok, mensaje, tablas}."""
    conn = None
    try:
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute("SHOW TABLES")
            tablas = [list(row.values())[0] for row in cursor.fetchall()]
        return {"ok": True, "mensaje": f"Conexión exitosa. {len(tablas)} tabla(s) encontrada(s).", "tablas": tablas}
    except Exception as e:
        return {"ok": False, "mensaje": _db_error_message("No fue posible conectar a MySQL", e), "tablas": []}
    finally:
        if conn is not None:
            conn.close()


def obtener_datos_honorario(codigo_soat: str) -> Optional[Dict[str, Any]]:
    """
    Consulta la tabla `honorarios` para obtener el grupo quirúrgico
    y los códigos de las líneas derivadas (cirujano, anestesia, etc.).

    Estructura esperada de la tabla `honorarios`:
        codigo_soat       VARCHAR(15)  — código del procedimiento padre
        grupo_quirurgico  INT          — grupo del 1 al 20+
        codigo_honorario  VARCHAR(15)  — código honorario cirujano/especialista
        codigo_anestesia  VARCHAR(15)  — código honorario anestesiólogo
        codigo_ayudantia  VARCHAR(15)  — código honorario ayudante (null si no aplica)
        codigo_sala       VARCHAR(15)  — código derechos de sala (null si no aplica)
        codigo_materiales VARCHAR(15)  — código materiales (null si no aplica)
        descripcion       VARCHAR(255) — descripción del procedimiento

    Returns:
        Diccionario con los datos o None si no se encuentra.
    """
    conn = None
    try:
        conn   = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM honorarios WHERE codigo_soat = %s LIMIT 1",
                (str(codigo_soat).strip(),)
            )
            row = cursor.fetchone()
        return row
    except Exception as e:
        raise RuntimeError(_db_error_message("Error al consultar honorarios", e))
    finally:
        if conn is not None:
            conn.close()

def buscar_soat_por_honorario(codigo_honorario: str, valor_cirujano: int = 0, año: str = "") -> list:
    """
    Busca todos los registros SOAT que compartan el mismo honorario en la DB.
    Si se provee valor_cirujano y año, valida cuál SOAT es el correcto
    comparando contra la tabla tarifas (columnas especialista_100/75/50).
    """
    conn = None
    try:
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM honorarios WHERE codigo_honorario = %s",
                (str(codigo_honorario).strip(),)
            )
            rows = cursor.fetchall()

        if not rows or not valor_cirujano or not año:
            return rows  # Sin validación adicional

        # Hay múltiples SOATs → validar cuál corresponde al valor cobrado
        tolerancia = 0.05
        def _safe_int(v):
            try: return int(float(str(v or 0)))
            except: return 0

        def _cerca(a, b):
            if b <= 0: return a == 0
            return abs(a - b) / b <= tolerancia

        candidatos_validos = []
        for row in rows:
            cod_h = str(row.get("codigo_honorario", "")).strip()
            conn_tarifa = None
            try:
                conn_tarifa = _get_connection()
                with conn_tarifa.cursor() as cur:
                    cur.execute(
                        "SELECT especialista_100, especialista_75, especialista_50 "
                        "FROM tarifas WHERE codigo_honorario = %s AND anio_tarifa = %s LIMIT 1",
                        (cod_h, str(año).strip())
                    )
                    tarifa = cur.fetchone()
                if tarifa:
                    v100 = _safe_int(tarifa.get("especialista_100", 0))
                    v75  = _safe_int(tarifa.get("especialista_75",  0))
                    v50  = _safe_int(tarifa.get("especialista_50",  0))
                    if _cerca(valor_cirujano, v100) or _cerca(valor_cirujano, v75) or _cerca(valor_cirujano, v50):
                        candidatos_validos.append(row)
            except Exception:
                pass
            finally:
                if conn_tarifa is not None:
                    conn_tarifa.close()

        return candidatos_validos if candidatos_validos else rows

    except Exception:
        return []
    finally:
        if conn is not None:
            conn.close()


def obtener_tarifa(codigo: str, año: str) -> Optional[Dict[str, Any]]:
    """
    Consulta la nueva tabla unificada `tarifas` usando el código de honorario
    y el año (anio_tarifa) respectivo del paciente.

    Devuelve todo el bloque precalculado de honorarios (especialista,
    anestesiologia, ayudantia, derechos_sala, materiales) con sus
    totales al 100%, 75% y 50%.
    """
    conn = None
    try:
        conn   = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM tarifas WHERE codigo_honorario = %s AND anio_tarifa = %s LIMIT 1",
                (str(codigo).strip(), str(año).strip())
            )
            row = cursor.fetchone()
        return row
    except Exception as e:
        raise RuntimeError(_db_error_message("Error al consultar tarifas unificadas", e))
    finally:
        if conn is not None:
            conn.close()


def buscar_renombre(codigo_honorario: str) -> Optional[Dict[str, Any]]:
    """
    Consulta la tabla `renombres` para obtener el nombre completo de un código de honorario.
    Detecta el tipo de componente por palabras clave en nombre_completo:
      - "Cirujano"      → "esp"
      - "Anestesiólogo" / "Anestesia" → "ane"
      - "Ayudantía"     → "ayu"
      - "Sala"          → "sal"
      - "Materiales"    → "mat"
    Retorna dict {codigo_honorario, nombre_completo, tipo} o None.
    """
    conn = None
    try:
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT codigo_honorario, nombre_completo FROM renombres WHERE codigo_honorario = %s LIMIT 1",
                (str(codigo_honorario).strip(),)
            )
            row = cursor.fetchone()
        if not row:
            return None
        nombre = row.get("nombre_completo", "").lower()
        if "cirujano" in nombre:
            tipo = "esp"
        elif "anestesi" in nombre:
            tipo = "ane"
        elif "ayudant" in nombre:
            tipo = "ayu"
        elif "sala" in nombre:
            tipo = "sal"
        elif "material" in nombre:
            tipo = "mat"
        else:
            tipo = "desconocido"
        row["tipo"] = tipo
        return row
    except Exception:
        return None
    finally:
        if conn is not None:
            conn.close()


def obtener_codigos_grupo(grupo_quirurgico) -> set:
    """
    Retorna todos los códigos de honorarios pertenecientes a un grupo quirúrgico específico.
    Busca en la tabla `renombres` por el número de grupo en el campo nombre_completo.
    
    Ejemplo: grupo_quirurgico = 9 o "09"
      → búsqueda: nombre_completo REGEXP ' 09([^0-9]|$)'
      → devuelve {39107, 39120, 39211, 39303, ...}
    """
    conn = None
    try:
        grupo_zfill = str(grupo_quirurgico).strip().zfill(2)   # "9" → "09", "12" → "12"
        conn = _get_connection()
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT codigo_honorario FROM renombres "
                "WHERE nombre_completo REGEXP %s",
                (f" {grupo_zfill}([^0-9]|$)",)
            )
            rows = cursor.fetchall()
        return {str(row["codigo_honorario"]) for row in rows}
    except Exception:
        return set()
    finally:
        if conn is not None:
            conn.close()
