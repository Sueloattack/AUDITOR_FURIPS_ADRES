"""
Extractor de Códigos con IA — Paso 2.3.
Usa OpenAI para analizar el texto de una glosa y extraer
los códigos SOAT y de honorarios necesarios para el reprocessing.
"""
import json
import re
from typing import Optional
from openai import OpenAI
import config
from services.glosa_router import ConfigGlosa
import httpx

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        if not config.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY no está configurada")
        http_client = httpx.Client(trust_env=False)
        _client = OpenAI(
            api_key=config.OPENAI_API_KEY,
            http_client=http_client
        )
    return _client


def extraer_codigos_con_ia(texto_glosa: str, config_glosa: ConfigGlosa) -> dict:
    """
    Se comunica con OpenAI para extraer códigos de una descripción de glosa.
    """
    cliente = _get_client()
    prompt_usuario = config_glosa.prompt_usuario_template.format(texto=texto_glosa)

    try:
        response = cliente.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": config_glosa.prompt_sistema},
                {"role": "user",   "content": prompt_usuario},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_completion_tokens=300,
        )

        raw = response.choices[0].message.content
        resultado = json.loads(raw)
        resultado["raw"] = raw
        return resultado

    except Exception as e:
        # Fallback si la IA falla o no devuelve JSON
        return _fallback_extraction(texto_glosa, str(e))


def _fallback_extraction(texto: str, error_context: str) -> dict:
    """
    Extracción de emergencia por regex enriquecida. 
    Busca códigos SOAT (16XXX) y honorarios (39XXX) con mayor agresividad.
    """
    codigo_soat = None
    codigo_honorario = None

    # 0. Patrones explícitos tipo "MAGNETICO 19402 / FISICO 39008"
    m_pair = re.search(
        r"MAGNETI\w*\s*[:\-]?\s*(\d{3,6}).{0,40}?FISI\w*\s*[:\-]?\s*(\d{3,6})",
        texto,
        re.IGNORECASE | re.DOTALL,
    )
    if m_pair:
        mag = m_pair.group(1)
        fis = m_pair.group(2)
        if re.fullmatch(r"(?:13|14|15|16|17|18|19|20|21)\d{3}", mag):
            codigo_soat = mag
        if re.fullmatch(r"39\d{3}", fis):
            codigo_honorario = fis
    
    # 1. Buscar honorario explícito (39XXX es el patrón estándar de especialista)
    match_h = re.search(r"(?:evidencia|registra\s*\(*se\s*evidencia|f[íi]sico.*?registra).*?(39\d{3})", texto, re.IGNORECASE)
    if match_h and not codigo_honorario:
        codigo_honorario = match_h.group(1)
    else:
        match_h = re.search(r"\b(39\d{3})\b", texto)
        if match_h and not codigo_honorario:
            codigo_honorario = match_h.group(1)

    # 2. Buscar SOAT padre explícito
    todos_soat = re.findall(r"\b((?:13|14|15|16|17|18|19|20|21)\d{3})\b", texto)
    
    if len(todos_soat) >= 2 and not codigo_soat:
        # Heurística: Si dice "físico registra X" o "visto en soporte X", ese es el padre.
        # Por simplicidad, si hay dos, el segundo suele ser el "físico" en la redacción de ADRES.
        codigo_soat = todos_soat[1] 
        codigo_reemp = todos_soat[0]
    elif len(todos_soat) == 1 and not codigo_soat:
        codigo_soat = todos_soat[0]
        codigo_reemp = todos_soat[0]
    else:
        codigo_soat = None
        codigo_reemp = None

    # 3. Si no hay SOAT directo, buscar cualquier número de 5 dígitos
    if not codigo_soat and not codigo_honorario:
        numeros = re.findall(r"\b(\d{5})\b", texto)
        if numeros:
            codigo_soat = numeros[0]
            codigo_reemp = numeros[0]
            if len(numeros) > 1:
                codigo_honorario = numeros[1]

    # Detectar porcentaje (100, 75, 50)
    porcentaje = None
    for p in ["100", "75", "50"]:
        if f"{p}%" in texto or f"{p} %" in texto:
            porcentaje = int(p)
            break

    return {
        "codigo_soat_padre": codigo_soat,
        "codigo_a_reemplazar": codigo_reemp,
        "codigo_honorario_cobrado": codigo_honorario,
        "porcentaje_liquidacion": porcentaje,
        "confianza": "baja",
        "fuente_padre": "inferido",
        "fuente_honorario": "inferido",
        "evidencia_padre": f"Candidato regex: {codigo_soat or 'N/D'}",
        "evidencia_honorario": f"Candidato regex: {codigo_honorario or 'N/D'}",
        "requires_manual_review": True,
        "notas": f"Fallo IA: {error_context}",
        "raw": texto,
    }


def _inferir_codigos_estructura(lineas_fin: list):
    """
    Infiere código padre SOAT y código honorario cirujano desde las líneas resultantes.
    """
    cod_padre = ""
    cod_honorario = ""

    for fila in lineas_fin or []:
        if not isinstance(fila, (list, tuple)) or len(fila) < 8:
            continue

        cod = str(fila[3]).strip()
        desc = str(fila[4]).upper().strip()
        try:
            tipo = str(fila[2]).strip()
            cant = int(float(fila[5] or 0))
            val = int(float(fila[7] or 0))
        except Exception:
            tipo = ""
            cant = -1
            val = -1

        if not cod_padre and tipo == "2" and cant == 0 and val == 0:
            cod_padre = cod

        if not cod_honorario and "HONORARIOS CIRUJANO" in desc:
            cod_honorario = cod

        if cod_padre and cod_honorario:
            break

    return cod_padre, cod_honorario


def _normalizar_justificacion_revisor(
    justificacion: str,
    estado: str,
    cod_padre: str,
    cod_honorario: str,
) -> str:
    base = (justificacion or "").strip()
    if not base:
        base = "Sin justificación detallada de la auditoría IA."

    # Compactar espacios para evitar textos largos/ruidosos.
    base = re.sub(r"\s+", " ", base)

    detalles = []
    if cod_padre:
        detalles.append(f"padre SOAT {cod_padre}")
    if cod_honorario:
        detalles.append(f"honorario cirujano {cod_honorario}")

    if detalles:
        etiqueta = "Estructura validada" if str(estado).upper() == "SUBSANADO" else "Estructura esperada"
        base = f"{base} {etiqueta}: {', '.join(detalles)}."

    return base


def auditar_resultado_final(
    glosa_desc: str,
    lineas_orig: list,
    lineas_fin: list,
    expected_parent: str = "",
    expected_honorario: str = "",
) -> dict:
    import time
    from services.glosa_router import PROMPT_SISTEMA_REVISOR
    
    orig_str = "\\n".join([str(l) for l in lineas_orig])
    fin_str = "\\n".join([str(l) for l in lineas_fin])
    
    texto_usuario = f"MOTIVO GLOSADO:\\n{glosa_desc}\\n\\nLÍNEAS ORIGINALES:\\n{orig_str}\\n\\nLÍNEAS RESULTANTES:\\n{fin_str}"
    
    cliente = _get_client()
    intentos = 0
    while intentos < 3:
        try:
            response = cliente.chat.completions.create(
                model=config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": PROMPT_SISTEMA_REVISOR},
                    {"role": "user",   "content": texto_usuario},
                ],
                response_format={"type": "json_object"},
                temperature=0.0,
                max_completion_tokens=250,
            )

            raw = response.choices[0].message.content
            resultado = json.loads(raw)

            cod_padre_inf, cod_honorario_inf = _inferir_codigos_estructura(lineas_fin)
            # Priorizar SIEMPRE los códigos esperados del flujo de negocio de la glosa actual.
            # La factura puede contener múltiples bloques y el primer bloque no siempre corresponde
            # al caso que está validando el auditor IA.
            cod_padre = (expected_parent or "").strip() or cod_padre_inf
            cod_honorario = (expected_honorario or "").strip() or cod_honorario_inf

            resultado["justificacion"] = _normalizar_justificacion_revisor(
                resultado.get("justificacion", ""),
                resultado.get("estado", ""),
                cod_padre,
                cod_honorario,
            )

            return resultado
        except Exception as e:
            intentos += 1
            time.sleep(1)
            
    return {"estado": "ERROR_IA", "justificacion": "Fallo la validación final.", "recomendacion": None}
