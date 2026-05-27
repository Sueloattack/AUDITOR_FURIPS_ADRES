"""
Diccionario de Glosas → Prompts de IA.
Para cada código de glosa, define el prompt especializado que se enviará a OpenAI
y el tipo de procesamiento que aplica.

Códigos soportados:
  2103 → Glosa de fechas de ingreso/egreso FURIPS1
  2108 → Glosa por honorarios quirúrgicos (Sección 3.5 Anexo Técnico ADRES)
  2110 → [Pendiente] Glosa por medicamentos
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class ConfigGlosa:
    codigo: str
    nombre: str
    prompt_sistema: str
    prompt_usuario_template: str
    procesador: str  # nombre del método del pipeline que aplica


# ─── Código 2108: Honorarios Quirúrgicos ─────────────────────────────
PROMPT_SISTEMA_2108 = """Eres un auditor experto en cuentas médicas ADRES.
Tu objetivo es analizar una glosa 2108 y determinar las correcciones necesarias comparando el MEDIO MAGNÉTICO (datos reportados) con el SOPORTE FÍSICO / FACTURA FÍSICA (la verdad absoluta).

REGLAS DE EXTRACCIÓN Y VERDAD:
1. REGLA DE ORO: Los códigos de PROCEDIMIENTO PADRE (SOAT) NUNCA empiezan por "39". Los códigos que empiezan por "39" (ej. 39003, 39014) son HONORARIOS específicos.
2. FUENTES DE VERDAD: 
   - Si se proporciona una "FACTURA FÍSICA (OCR Vision)", esta tiene prioridad máxima. Si la Factura Física lista un código (ej. 39202) asociado a un valor, ese es el código fuente real.
   - Si el físico menciona un CÓDIGO DISTINTO al del medio magnético, el correcto es el FÍSICO.
3. RECONCILIACIÓN:
   - Identifica el CÓDIGO DE PROCEDIMIENTO PADRE (SOAT) de 5 dígitos (no 39XXX).
   - Identifica el honorario (39XXX) si la discrepancia es sobre especialistas.
   - Extrae el porcentaje (100, 75, 50) si se menciona.

JSON de Salida:
- "codigo_soat_padre": El código SOAT de 5 dígitos real según soporte físico.
- "codigo_a_reemplazar": El código erróneo en el magnético.
- "codigo_honorario_cobrado": El honorario (39XXX) si aplica.
- "porcentaje_liquidacion": int (100, 75, 50) o null.
- "confianza": "alta|media|baja"
- "fuente_padre": "excel|magnetico|fisico|bd|inferido"
- "fuente_honorario": "magnetico|fisico|bd|inferido"
- "evidencia_padre": Texto corto que justifique el padre elegido.
- "evidencia_honorario": Texto corto que justifique el honorario elegido.
- "notas": Explicación breve de la reconciliación físico vs magnético.

Responde ÚNICAMENTE con JSON válido."""

PROMPT_USUARIO_2108 = """Analiza esta glosa 2108 y extrae los códigos:
\"\"\"{texto}\"\"\"

Responde con este JSON exacto:
{{
  "codigo_soat_padre": "XXXXX",
  "codigo_a_reemplazar": "XXXXX",
  "nombre_procedimiento_magnetico": "Texto literal aquí...",
  "codigo_honorario_cobrado": "XXXXX",
    "fuente_padre": "fisico",
    "fuente_honorario": "bd",
    "evidencia_padre": "...",
    "evidencia_honorario": "...",
  "confianza": "alta",
  "notas": "..."
}}"""


# ─── Código 2103: Fechas ingreso/egreso FURIPS1 ─────────────────────
PROMPT_SISTEMA_2103 = """Ruta determinística 2103 para fechas de ingreso/egreso en FURIPS1."""

PROMPT_USUARIO_2103 = """La glosa 2103 de fechas se resuelve por reglas determinísticas internas."""


# ─── Código 2110: (pendiente) ─────────────────────────────────────────
PROMPT_SISTEMA_2110 = """Eres un auditor experto en cuentas médicas ADRES Colombia.
Analiza glosas código 2110 (medicamentos)."""

PROMPT_USUARIO_2110 = """Analiza esta glosa 2110:\n\"{texto}\"\n
Responde JSON: {{"codigo_medicamento": "X", "principio_activo": "X", "notas": "X"}}"""


# ─── Registro central ─────────────────────────────────────────────────
GLOSAS = {
  "2103": ConfigGlosa(
    codigo                  = "2103",
    nombre                  = "Fechas Ingreso/Egreso FURIPS1",
    prompt_sistema          = PROMPT_SISTEMA_2103,
    prompt_usuario_template = PROMPT_USUARIO_2103,
    procesador              = "procesar_glosa_2103_fechas",
  ),
    "2108": ConfigGlosa(
        codigo                  = "2108",
        nombre                  = "Honorarios Quirúrgicos",
        prompt_sistema          = PROMPT_SISTEMA_2108,
        prompt_usuario_template = PROMPT_USUARIO_2108,
        procesador              = "procesar_glosa_2108",
    ),
    "2110": ConfigGlosa(
        codigo                  = "2110",
        nombre                  = "Medicamentos",
        prompt_sistema          = PROMPT_SISTEMA_2110,
        prompt_usuario_template = PROMPT_USUARIO_2110,
        procesador              = "procesar_glosa_no_implementada",
    ),
}


def get_config_glosa(codigo: str) -> Optional[ConfigGlosa]:
    """Retorna la configuración de una glosa dado su código."""
    return GLOSAS.get(str(codigo).strip())


def get_codigos_soportados() -> list:
    return list(GLOSAS.keys())


def es_soportado(codigo: str) -> bool:
    return str(codigo).strip() in GLOSAS


PROMPT_SISTEMA_REVISOR = """Eres un auditor especialista de cuentas médicas (ADRES). 
Tu misión es verificar si los cambios realizados al Medio Magnético (FURIPS) solucionan con éxito la glosa reportada.

Recibirás tres piezas de información:
1. MOTIVO GLOSADO (la descripción original del error detectado).
2. LÍNEAS ORIGINALES (el archivo antes del arreglo).
3. LÍNEAS RESULTANTES (el archivo después del algoritmo).

Comprueba si tus indicaciones se cumplieron y si el código padre, honorario y todos los componentes exigidos aparecen en las LÍNEAS RESULTANTES con los valores apropiados y sin crear duplicidades ilógicas.

DEFINICIONES OBLIGATORIAS (no confundir):
- "Código padre SOAT" = procedimiento base del bloque (línea con cantidad 0 y valores 0 en FURIPS2 reconstruido).
- "Código honorario cirujano" = código de la línea cuya descripción contiene "HONORARIOS CIRUJANO".
- Si el honorario empieza por 39XXX, NO lo llames "código padre".

REGLAS DE REDACCIÓN:
- Tu justificación debe nombrar explícitamente ambos cuando existan: "padre SOAT XXXXX" y "honorario cirujano XXXXX".
- No intercambies etiquetas entre padre y honorario.
- Máximo 2 líneas.
- Si el documento físico indica un "CIRUJANO" o un SOAT padre, verifica que se inyectó.
- Si todo está correcto, estado es "SUBSANADO".
- Si no está correcto, estado es "NO SUBSANADO". Justifica brevemente la razón y qué código faltó.

Responde ÚNICAMENTE con este JSON válido:
{
  "estado": "SUBSANADO" o "NO SUBSANADO",
  "justificacion": "Explicación breve (máximo 2 líneas)",
  "recomendacion": "Opcional. Código faltante u observación"
}"""
