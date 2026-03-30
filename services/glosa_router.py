"""
Diccionario de Glosas → Prompts de IA.
Para cada código de glosa, define el prompt especializado que se enviará a OpenAI
y el tipo de procesamiento que aplica.

Códigos soportados:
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
Tu objetivo es analizar una glosa 2108 y determinar las correcciones necesarias para que el archivo magnético coincida exactamente con la evidencia FÍSICA.

REGLAS DE EXTRACCIÓN:
1. REGLA DE ORO: Los códigos de PROCEDIMIENTO PADRE (SOAT) NUNCA empiezan por "39". Cualquier código que comience por "39" (ej. 39003, 39014) es EXCLUSIVAMENTE un código de honorarios ("codigo_honorario_cobrado").
2. Identifica el CÓDIGO DE PROCEDIMIENTO PADRE SOAT en el Medio Magnético. Si no existe un código numérico explícito en el texto de la glosa, BÚSCALO directamente en las Líneas Facturadas del MEDIO MAGNÉTICO que te proporcionaré, usando el NOMBRE del procedimiento (ej: "Extracción quirúrgica de material...").
3. Identifica qué se reportó en el SOPORTE FÍSICO (la verdad absoluta).

Si el físico dicta un CÓDIGO DE PROCEDIMIENTO PADRE DISTINTO (diferente al magnético y que NO empiece por 39), el verdadero "codigo_soat_padre" es el FÍSICO, y el "codigo_a_reemplazar" es el MAGNÉTICO.
Si el físico solo discute honorarios (ej. 39003 CIRUJANO), el "codigo_soat_padre" sigue siendo el del magnético (búscalo en las Líneas Facturadas si es necesario), y el "codigo_honorario_cobrado" es el físico.

JSON de Salida:
- "codigo_soat_padre": El código SOAT de 5 dígitos (que no empiece por 39). Si no lo encuentras numéricamente en ningún lado, devuelve null.
- "codigo_a_reemplazar": El código reportado erróneamente en el MAGNÉTICO (si es idéntico al físico o no existe, pon el mismo del padre o null).
- "nombre_procedimiento_magnetico": El nombre literal del procedimiento reportado en el medio magnético, si existe (útil como comodín si falta el código).
- "codigo_honorario_cobrado": El honorario dictado en el físico (si aplica, sino null).
- "confianza": "alta|media|baja"
- "notas": Breve explicación de la discrepancia.
Responde ÚNICAMENTE con JSON válido."""

PROMPT_USUARIO_2108 = """Analiza esta glosa 2108 y extrae los códigos:
\"\"\"{texto}\"\"\"

Responde con este JSON exacto:
{{
  "codigo_soat_padre": "XXXXX",
  "codigo_a_reemplazar": "XXXXX",
  "nombre_procedimiento_magnetico": "Texto literal aquí...",
  "codigo_honorario_cobrado": "XXXXX",
  "confianza": "alta",
  "notas": "..."
}}"""


# ─── Código 2110: (pendiente) ─────────────────────────────────────────
PROMPT_SISTEMA_2110 = """Eres un auditor experto en cuentas médicas ADRES Colombia.
Analiza glosas código 2110 (medicamentos)."""

PROMPT_USUARIO_2110 = """Analiza esta glosa 2110:\n\"{texto}\"\n
Responde JSON: {{"codigo_medicamento": "X", "principio_activo": "X", "notas": "X"}}"""


# ─── Registro central ─────────────────────────────────────────────────
GLOSAS = {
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
- Si el documento físico indica un "CIRUJANO" o un SOAT padre, verifica que se inyectó.
- Si todo está correcto, estado es "SUBSANADO".
- Si no está correcto, estado es "NO SUBSANADO". Justifica brevemente la razón y qué código faltó.

Responde ÚNICAMENTE con este JSON válido:
{
  "estado": "SUBSANADO" o "NO SUBSANADO",
  "justificacion": "Explicación breve (máximo 2 líneas)",
  "recomendacion": "Opcional. Código faltante u observación"
}"""
