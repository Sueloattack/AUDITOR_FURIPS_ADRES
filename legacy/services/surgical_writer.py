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
from services.parser import get_campo


def _get_val(fila: list) -> int:
    try:
        return int(float(fila[f2.IDX_VLR_TOTAL]))
    except:
        return 0


def _resolver_consecutivo_base(lineas: List[List[str]], consecutivo_fallback: int) -> str:
    """Preserva el consecutivo original de la factura para todas las líneas reconstruidas."""
    conteo: dict[str, int] = {}
    for fila in lineas:
        consecutivo = get_campo(fila, f2.IDX_CONSECUTIVO).strip()
        if consecutivo:
            conteo[consecutivo] = conteo.get(consecutivo, 0) + 1

    if conteo:
        return max(conteo.items(), key=lambda item: (item[1], item[0]))[0]
    return str(consecutivo_fallback)


def clasificar_lineas_quirurgicas(
    lineas: List[List[str]],
    codigo_soat: str,
    codigo_honorario_cirujano: str,
    buscar_renombre_fn: Callable,
    codigo_reemplazar: str = None,
    log_fn: Callable = None,
) -> Dict[str, List[List[str]]]:
    """
    Clasifica cada línea en: esp / ane / ayu / sal / mat
    - codigo_soat o codigo_honorario_cirujano con valor > 0 → CIRUJANO
    - Cualquier otro código con valor > 0 → consultar renombres
    - Líneas con cantidad=0 y valor=0 → ignorar (son padres viejos)
    """
    categorias: Dict[str, List[List[str]]] = {
        "esp": [], "ane": [], "ayu": [], "sal": [], "mat": [], "misc": []
    }
    cod_soat_n = str(codigo_soat).strip()
    cod_h_n    = str(codigo_honorario_cirujano).strip()
    cod_r_n    = str(codigo_reemplazar).strip() if codigo_reemplazar else None

    for fila in lineas:
        cod = fila[f2.IDX_CODIGO].strip()
        val = _get_val(fila)
        desc = get_campo(fila, f2.IDX_DESCRIPCION).upper().strip()

        # Ignorar líneas padre vacías
        try:
            if int(float(fila[f2.IDX_CANTIDAD])) == 0 and val == 0:
                if log_fn: log_fn(f"    [OMITIDO] [{cod}] es línea padre $0, se regenerará")
                continue
        except:
            pass

        # Consultar renombres para identificar el resto
        renombre = buscar_renombre_fn(cod) if buscar_renombre_fn else None
        
        # Si es el código físico/reemplazo, pero el renombre dice que es ANESTESIA o SALA,
        # NO lo tratamos como Especialista (Cirujano) para no duplicar bloques.
        if cod == cod_h_n or cod == cod_soat_n or (cod_r_n and cod == cod_r_n):
             # Solo omitir si la línea YA TIENE la estructura completa (con GRUPO NN);
             # si solo tiene "HONORARIOS CIRUJANO" sin GRUPO, necesita ser corregida.
             if cod == cod_h_n and re.search(r"HONORARIOS CIRUJANO[\s\-]+GRUPO[\s\-]*\d+", desc, re.IGNORECASE):
                 if log_fn: log_fn(f"    [OMITIDO] [{cod}] línea de honorario ya completamente estructurada con GRUPO, no se reutiliza")
                 continue
             if renombre and renombre.get("tipo") in ["ane", "ayu", "sal", "mat"]:
                 tipo = renombre.get("tipo")
                 categorias[tipo].append(fila)
                 if log_fn: log_fn(f"    [{tipo.upper():<3}] [{cod}] ${val:,} → Priorizado como {tipo} (Renombre)")
                 continue
             else:
                 categorias["esp"].append(fila)
                 if log_fn: log_fn(f"    [ESP]  [{cod}] ${val:,} → Especialista (Fisico o Reemplazo)")
                 continue

        if renombre:
            tipo  = renombre.get("tipo", "desconocido")
            nombre = renombre.get("nombre_completo", cod)
            if tipo in categorias:
                categorias[tipo].append(fila)
                if log_fn: log_fn(f"    [{tipo.upper():<3}] [{cod}] ${val:,} → {nombre}")
            else:
                categorias["misc"].append(fila)
                if log_fn: log_fn(f"    [???] [{cod}] tipo '{tipo}' no reconocido — guardado en misc")
        else:
            categorias["misc"].append(fila)
            if log_fn: log_fn(f"    [SKIP] [{cod}] fuera de renombres — guardado en misc para no perderlo")

    return categorias


def organizar_bloques_originales(
    factura: str,
    codigo_padre: str,
    lineas_originales: List[List[str]],
    datos_honorario: Dict[str, Any],
    consecutivo_ini: int,
    codigo_reemplazar: str = None,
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
    consecutivo_base = _resolver_consecutivo_base(lineas_originales, consecutivo_ini)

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
        lineas_originales, codigo_padre, cod_h, buscar_renombre_fn, codigo_reemplazar, log_fn
    )

    especialistas = sorted(categorias["esp"], key=_get_val, reverse=True)
    hijos = {k: sorted(v, key=_get_val, reverse=True) for k, v in categorias.items() if k not in ["esp", "misc"]}
    misc  = categorias["misc"]

    if log_fn:
        for cat, items in categorias.items():
            if items:
                log_fn(f"    => {cat.upper()}: {len(items)} línea(s)")

    datos_tarifa = datos_honorario.get("_tarifa_cache")  # puede venir pre-calculado

    if not especialistas:
        # Generación sintética del cirujano si hay componentes de apoyo
        hay_hijos = any(v for v in hijos.values())
        if hay_hijos and cod_h and datos_tarifa:
            from services.furips2_processor import detectar_porcentaje
            
            map_prefijos = {
                "ane": "anestesiologia", "ayu": "ayudantia",
                "sal": "derechos_sala", "mat": "materiales"
            }
            
            for cat, items in hijos.items():
                if items:
                    primer_hijo = items[0]
                    prefijo_hijo = map_prefijos.get(cat, cat)
                    val_hijo = _get_val(primer_hijo)
                    
                    pct_hijo, _ = detectar_porcentaje(val_hijo, datos_tarifa, prefijo=prefijo_hijo)
                    v100_esp = int(float(str(datos_tarifa.get("especialista_100", 0) or 0).replace(",", ".")))
                    val_cirujano = int(v100_esp * (pct_hijo / 100.0))
                    
                    fila_sintetica = list(primer_hijo)
                    fila_sintetica[f2.IDX_CODIGO] = cod_h
                    fila_sintetica[f2.IDX_VLR_TOTAL] = str(val_cirujano)
                    fila_sintetica[f2.IDX_VLR_UNIT] = str(val_cirujano)
                    try:
                        fila_sintetica[f2.IDX_VLR_RECLAM] = str(val_cirujano)
                    except IndexError:
                        pass
                    
                    especialistas.append(fila_sintetica)
                    if log_fn: log_fn(f"    ℹ Cirujano ausente. Inyectando línea sintética [{cod_h}] al {pct_hijo}% (${val_cirujano:,})")
                    break

        if not especialistas:
            if log_fn: log_fn("    ⚠ No se encontraron líneas quirúrgicas para procesar el bloque.")
            return []

    bloques_finales = []

    # Para cada especialista buscamos los hijos que tienen el MISMO porcentaje
    # (el primer hijo compatible de cada categoría se asigna a este bloque)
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
        if (
            not desc_limpia
            or desc_limpia.startswith("-")
            or "HONORARIOS" in desc_limpia.upper()
            or "-GRUPO-" in desc_limpia.upper()
        ):
            desc_limpia = desc_proc

        padre_row = [
            factura, consecutivo_base, "2", codigo_padre,
            desc_limpia[:100],
            "0", "0", "0", "0"
        ]
        bloque_actual.append(padre_row)

        # B) Cirujano — preservar el valor original, actualizar código y descripción
        esp_copy = list(esp_fila)
        esp_copy[f2.IDX_CONSECUTIVO] = consecutivo_base
        # Si no hay código de honorario mapeado, usamos el código que traía la línea (que suele ser el SOAT)
        esp_copy[f2.IDX_CODIGO]      = cod_h if cod_h else get_campo(esp_fila, f2.IDX_CODIGO).strip()
        esp_copy[f2.IDX_DESCRIPCION] = f2.FORMATO_DESC_CIRUJANO.format(cod_padre=codigo_padre, grupo=grupo_str)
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
                h_copy[f2.IDX_CONSECUTIVO] = consecutivo_base
                h_copy[f2.IDX_DESCRIPCION] = template.format(cod_padre=codigo_padre, grupo=grupo_str)
                bloque_actual.append(h_copy)

        if log_fn:
            log_fn(f"    ✓ Bloque {idx+1} generado ({len(bloque_actual)} filas), cirujano ${esp_val:,}")
        bloques_finales.extend(bloque_actual)

    # E) Devolver líneas 'misc' (desconocidas) para asegurar integridad
    for fila_misc in misc:
        bloques_finales.append(list(fila_misc))
        if log_fn: log_fn(f"    ⚠ Línea desconocida conservada: {fila_misc[f2.IDX_CODIGO]}")

    return bloques_finales


def reemplazar_lineas_en_furips2(
    todas_las_filas: List[List[str]],
    numero_factura: str,
    nuevas_lineas: List[List[str]],
    codigos_a_borrar: set,
    indices_a_borrar: List[int] = None,
    log_fn: Callable = None,
) -> List[List[str]]:
    """
    Borra todas las líneas quirúrgicas dispersas e inyecta el bloque unificado
    en la posición del primer hallazgo.
    """
    factura_norm = numero_factura.strip()

    indices_explicitos = set(indices_a_borrar or [])

    # Identificar todos los índices a borrar
    indices_a_borrar_set = set()
    primer_indice = None

    if indices_explicitos:
        for idx in sorted(indices_explicitos):
            if 0 <= idx < len(todas_las_filas):
                fila = todas_las_filas[idx]
                if fila and fila[f2.IDX_FACTURA].strip() == factura_norm:
                    indices_a_borrar_set.add(idx)
                    if primer_indice is None:
                        primer_indice = idx
    else:
        for i, fila in enumerate(todas_las_filas):
            if not fila or fila[f2.IDX_FACTURA].strip() != factura_norm:
                continue
            cod = fila[f2.IDX_CODIGO].strip()
            if any(cod == c or cod == f"0{c}" or cod.endswith(c) for c in codigos_a_borrar):
                indices_a_borrar_set.add(i)
                if primer_indice is None:
                    primer_indice = i
            else:
                try:
                    if (fila[f2.IDX_TIPO].strip() == "2"
                            and int(float(fila[f2.IDX_CANTIDAD] or 0)) == 0
                            and int(float(fila[f2.IDX_VLR_TOTAL] or 0)) == 0
                            and cod in codigos_a_borrar):
                        indices_a_borrar_set.add(i)
                        if primer_indice is None:
                            primer_indice = i
                except:
                    pass

    if not indices_a_borrar_set or primer_indice is None:
        if log_fn: log_fn("    ⚠ No se encontraron líneas a reemplazar — FURIPS sin cambios")
        return todas_las_filas

    if not nuevas_lineas:
        if log_fn: log_fn("    ✗ Bloque de reemplazo vacío — NO se borrarán las líneas originales")
        return todas_las_filas  # ← SALVAGUARDA CRÍTICA: nunca borrar si no hay qué insertar

    if log_fn:
        log_fn(f"    Borrando {len(indices_a_borrar_set)} líneas e insertando {len(nuevas_lineas)} nuevas en pos {primer_indice}")

    resultado       = []
    ya_insertadas   = False

    for i, fila in enumerate(todas_las_filas):
        if i == primer_indice and not ya_insertadas:
            resultado.extend(nuevas_lineas)
            ya_insertadas = True
            continue
        if i in indices_a_borrar_set:
            continue
        resultado.append(fila)

    return resultado
