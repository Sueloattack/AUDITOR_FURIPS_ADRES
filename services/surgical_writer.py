"""
Reorganización Estructural Quirúrgica — Paso 2.5 (Integridad de Datos).

Flujo de clasificación:
  1. Para cada línea de la factura con valor > 0:
     - Si su código es el codigo_soat o codigo_honorario → CIRUJANO (línea mal estructurada en el FURIPS)
     - Si está en la tabla renombres → clasificar por nombre_completo
  2. Construir bloques contiguos (Padre $0 → Cirujano → Anestesia → Ayudantía → Sala → Materiales)
  3. El Padre solo lleva el nombre del procedimiento, SIN prefijo de código de honorario.
"""
import re
from typing import List, Dict, Optional, Any, Callable
from schemas import furips2_schema as f2


def _get_val(fila: list) -> int:
    try:
        return int(float(fila[f2.IDX_VLR_TOTAL]))
    except:
        return 0


def clasificar_lineas_quirurgicas(
    lineas: List[List[str]],
    codigo_soat: str,
    codigo_honorario_cirujano: str,
    buscar_renombre_fn: Callable,
    log_fn: Callable = None,
) -> Dict[str, List[List[str]]]:
    """
    Clasifica cada línea en: esp / ane / ayu / sal / mat
    - codigo_soat o codigo_honorario_cirujano con valor > 0 → CIRUJANO
    - Cualquier otro código con valor > 0 → consultar renombres
    - Líneas con cantidad=0 y valor=0 → ignorar (son padres viejos)
    """
    categorias: Dict[str, List[List[str]]] = {
        "esp": [], "ane": [], "ayu": [], "sal": [], "mat": []
    }
    cod_soat_n = str(codigo_soat).strip()
    cod_h_n    = str(codigo_honorario_cirujano).strip()

    for fila in lineas:
        cod = fila[f2.IDX_CODIGO].strip()
        val = _get_val(fila)

        # Ignorar líneas padre vacías
        try:
            if int(float(fila[f2.IDX_CANTIDAD])) == 0 and val == 0:
                if log_fn: log_fn(f"    [OMITIDO] [{cod}] es línea padre $0, se regenerará")
                continue
        except:
            pass

        # ¿Es el cirujano/especialista?
        # En un FURIPS mal estructurado, el código puede ser el SOAT padre (16347)
        # o el honorario (39007) con valor > 0. Ambos se tratan como cirujano.
        if cod == cod_soat_n or cod == cod_h_n or cod == f"0{cod_h_n}":
            categorias["esp"].append(fila)
            if log_fn: log_fn(f"    [ESP]  [{cod}] ${val:,} → Cirujano/Especialista")
            continue

        # Consultar renombres para identificar el resto
        renombre = buscar_renombre_fn(cod) if buscar_renombre_fn else None
        if renombre:
            tipo  = renombre.get("tipo", "desconocido")
            nombre = renombre.get("nombre_completo", cod)
            if tipo in categorias:
                categorias[tipo].append(fila)
                if log_fn: log_fn(f"    [{tipo.upper():<3}] [{cod}] ${val:,} → {nombre}")
            else:
                if log_fn: log_fn(f"    [???] [{cod}] tipo '{tipo}' no reconocido — ignorado")
        else:
            if log_fn: log_fn(f"    [SKIP] [{cod}] no está en renombres — se conserva sin tocar")

    return categorias


def organizar_bloques_originales(
    factura: str,
    codigo_padre: str,
    lineas_originales: List[List[str]],
    datos_honorario: Dict[str, Any],
    consecutivo_ini: int,
    buscar_renombre_fn: Callable = None,
    log_fn: Callable = None,
) -> List[List[str]]:
    """
    Construye los bloques ADRES 3.5 a partir de las líneas originales.
    Preserva valores exactos. El Padre lleva solo el nombre del procedimiento.
    """
    if not lineas_originales:
        return []

    cod_h      = str(datos_honorario.get("codigo_honorario", "")).strip()
    grupo_str  = str(datos_honorario.get("grupo_quirurgico", "00")).zfill(2)
    desc_proc  = str(datos_honorario.get("descripcion", "PROCEDIMIENTO " + codigo_padre)).strip()

    # Fallback: Intentar extraer grupo de las descripciones originales si no viene en BD
    if grupo_str == "00":
        for l_orig in lineas_originales:
            d_l = get_campo(l_orig, f2.IDX_DESCRIPCION).upper()
            m_g = re.search(r"GRUPO\s*(\d{1,2})", d_l)
            if m_g:
                grupo_str = m_g.group(1).zfill(2)
                if log_fn: log_fn(f"    ℹ Grupo '{grupo_str}' extraído de descripción original.")
                break

    if log_fn: log_fn(f"    Clasificando {len(lineas_originales)} líneas para bloque {codigo_padre} (Grupo {grupo_str})...")

    categorias = clasificar_lineas_quirurgicas(
        lineas_originales, codigo_padre, cod_h, buscar_renombre_fn, log_fn
    )

    especialistas = sorted(categorias["esp"], key=_get_val, reverse=True)
    hijos = {k: sorted(v, key=_get_val, reverse=True) for k, v in categorias.items() if k != "esp"}

    if log_fn:
        for cat, items in categorias.items():
            if items:
                log_fn(f"    => {cat.upper()}: {len(items)} línea(s)")

    if not especialistas:
        if log_fn: log_fn("    ⚠ No se encontraron líneas de cirujano. Bloque no generado.")
        return []

    bloques_finales = []
    consecutivo     = consecutivo_ini

    # Para cada especialista buscamos los hijos que tienen el MISMO porcentaje
    # (el primer hijo compatible de cada categoría se asigna a este bloque)
    datos_tarifa = datos_honorario.get("_tarifa_cache")  # puede venir pre-calculado

    for idx, esp_fila in enumerate(especialistas):
        esp_val  = _get_val(esp_fila)
        bloque_actual = []

        # Detectar porcentaje de este cirujano específico
        pct_esp = 100
        if datos_tarifa:
            from services.furips2_processor import detectar_porcentaje
            pct_esp, msg_pct = detectar_porcentaje(esp_val, datos_tarifa, prefijo="especialista")
            if log_fn: log_fn(f"    Bloque {idx+1}: Cirujano ${esp_val:,} → {msg_pct}")

        # A) Línea Padre ($0) — solo nombre del procedimiento, sin código de honorario
        desc_orig  = esp_fila[f2.IDX_DESCRIPCION].strip()
        desc_limpia = re.sub(r"^\d{4,6}\s+", "", desc_orig).strip()
        if not desc_limpia or desc_limpia.startswith("-"):
            desc_limpia = desc_proc

        padre_row = [
            factura, str(consecutivo), "2", codigo_padre,
            desc_limpia[:100],
            "0", "0", "0", "0"
        ]
        consecutivo += 1
        bloque_actual.append(padre_row)

        # B) Cirujano — preservar el valor original, actualizar código y descripción
        esp_copy = list(esp_fila)
        esp_copy[f2.IDX_CONSECUTIVO] = str(consecutivo)
        # Si no hay código de honorario mapeado, usamos el código que traía la línea (que suele ser el SOAT)
        esp_copy[f2.IDX_CODIGO]      = cod_h if cod_h else get_campo(esp_fila, f2.IDX_CODIGO).strip()
        esp_copy[f2.IDX_DESCRIPCION] = f2.FORMATO_DESC_CIRUJANO.format(cod_padre=codigo_padre, grupo=grupo_str)
        consecutivo += 1
        bloque_actual.append(esp_copy)

        # C) Hijos en orden ADRES — usar el primer hijo compatible con el MISMO porcentaje
        orden_hijos = [
            ("ane", f2.FORMATO_DESC_ANESTESIA),
            ("ayu", f2.FORMATO_DESC_AYUDANTIA),
            ("sal", f2.FORMATO_DESC_SALA),
            ("mat", f2.FORMATO_DESC_MATERIALES),
        ]
        
        # Mapeo de categorías internas a prefijos de columnas SQL en la tabla de tarifas
        map_prefijos = {
            "esp": "especialista",
            "ane": "anestesiologia",
            "ayu": "ayudantia",
            "sal": "derechos_sala",
            "mat": "materiales"
        }

        for cat, template in orden_hijos:
            hijo_elegido = None
            prefix_sql = map_prefijos.get(cat, cat)
            
            for i, h_fila in enumerate(hijos[cat]):
                h_val = _get_val(h_fila)
                # Elegir el hijo cuyo porcentaje coincide con el del cirujano
                if datos_tarifa:
                    from services.furips2_processor import detectar_porcentaje
                    pct_h, _ = detectar_porcentaje(h_val, datos_tarifa, prefijo=prefix_sql)
                    if pct_h == pct_esp:
                        hijo_elegido = hijos[cat].pop(i)
                        break
                else:
                    # Sin tarifa: tomar el primero disponible
                    hijo_elegido = hijos[cat].pop(0)
                    break

            if hijo_elegido:
                h_copy = list(hijo_elegido)
                h_copy[f2.IDX_CONSECUTIVO] = str(consecutivo)
                h_copy[f2.IDX_DESCRIPCION] = template.format(cod_padre=codigo_padre, grupo=grupo_str)
                consecutivo += 1
                bloque_actual.append(h_copy)

        if log_fn:
            log_fn(f"    ✓ Bloque {idx+1} generado ({len(bloque_actual)} filas), cirujano ${esp_val:,}")
        bloques_finales.extend(bloque_actual)

    # D) Devolver a la factura cualquier línea hija recolectada que no haya encajado matemáticamente 
    # en ningún cirujano (por ej. materiales 100% cobrados una sola vez, pero que vimos durante 
    # el procesamiento de una cirugía al 50%).
    for items in hijos.values():
        for fila_sobrante in items:
            bloques_finales.append(list(fila_sobrante))
            if log_fn:
                log_fn(f"    ⚠ Línea sobrante devuelta al FURIPS sin procesar: {fila_sobrante[f2.IDX_CODIGO]}")

    return bloques_finales


def reemplazar_lineas_en_furips2(
    todas_las_filas: List[List[str]],
    numero_factura: str,
    nuevas_lineas: List[List[str]],
    codigos_a_borrar: set,
    log_fn: Callable = None,
) -> List[List[str]]:
    """
    Borra todas las líneas quirúrgicas dispersas e inyecta el bloque unificado
    en la posición del primer hallazgo.
    """
    factura_norm = numero_factura.strip()

    # Identificar todos los índices a borrar
    indices_a_borrar = set()
    primer_indice    = None

    for i, fila in enumerate(todas_las_filas):
        if not fila or fila[f2.IDX_FACTURA].strip() != factura_norm:
            continue
        cod = fila[f2.IDX_CODIGO].strip()
        if any(cod == c or cod == f"0{c}" or cod.endswith(c) for c in codigos_a_borrar):
            indices_a_borrar.add(i)
            if primer_indice is None:
                primer_indice = i
        # También limpiar líneas padre originales ($0 que ya existían)
        else:
            try:
                if (fila[f2.IDX_TIPO].strip() == "2"
                        and int(float(fila[f2.IDX_CANTIDAD] or 0)) == 0
                        and int(float(fila[f2.IDX_VLR_TOTAL] or 0)) == 0
                        and cod in codigos_a_borrar):
                    indices_a_borrar.add(i)
                    if primer_indice is None:
                        primer_indice = i
            except:
                pass

    if not indices_a_borrar or primer_indice is None:
        if log_fn: log_fn("    ⚠ No se encontraron líneas a reemplazar — FURIPS sin cambios")
        return todas_las_filas

    if not nuevas_lineas:
        if log_fn: log_fn("    ✗ Bloque de reemplazo vacío — NO se borrarán las líneas originales")
        return todas_las_filas  # ← SALVAGUARDA CRÍTICA: nunca borrar si no hay qué insertar

    if log_fn:
        log_fn(f"    Borrando {len(indices_a_borrar)} líneas e insertando {len(nuevas_lineas)} nuevas en pos {primer_indice}")

    resultado       = []
    ya_insertadas   = False

    for i, fila in enumerate(todas_las_filas):
        if i == primer_indice and not ya_insertadas:
            resultado.extend(nuevas_lineas)
            ya_insertadas = True
            continue
        if i in indices_a_borrar:
            continue
        resultado.append(fila)

    return resultado
