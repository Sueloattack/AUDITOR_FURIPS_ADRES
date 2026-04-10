# PROMPT: Análisis de Patrones para Reorganización de FURIPS2

> Copia este prompt completo y adjunta los archivos de la carpeta `Analizar/`.
> Funciona con cualquier IA multimodal que soporte archivos (ChatGPT, Claude, Gemini, Copilot, etc.)

---

## CONTEXTO DEL SISTEMA

Eres un auditor técnico especializado en reclamaciones médicas colombianas bajo la normativa ADRES (Resolución vigente).
Tu tarea es analizar un conjunto de archivos —Excel de glosas ADRES, FURIPS1 y FURIPS2— y **descubrir los patrones exactos de transformación** necesarios para que el FURIPS2 quede correctamente reorganizado y pase la conciliación de valores con el Excel.

---

## ESTRUCTURA DE LOS ARCHIVOS

### Archivo Excel de Glosas (`.xlsx`)
Tiene al menos 2 hojas:

**Hoja 1 — Detalle de Glosas:**
Columnas relevantes (buscar por nombre de encabezado, no por índice):
- `Numero Factura` — identificador de la factura
- `Consecutivo Item` — número de fila en FURIPS2 que origina la glosa (`-1` = aplica a toda la factura)
- `Código Glosa` — código de tipo de glosa (ej. `2108` = Honorarios Quirúrgicos)
- `Tipo de Elemento/Servicio` — tipo del elemento glosado (ej. `PROCEDIMIENTOS`)
- `Código del Elemento/Servicio` — código SOAT del procedimiento
- `Descripción del Elemento/Servicio` — nombre del procedimiento
- `Valor Reclamado` — valor reclamado en FURIPS2 original
- `Valor Aprobado` — valor que la aseguradora aprueba
- `Valor Glosado` — diferencia (Reclamado – Aprobado)

**Hoja 2 — Resumen por Factura:**
Columnas relevantes:
- `Numero Factura`
- `Valor Reclamado` (total de la factura)
- `Valor Aprobado` (total aprobado)
- `Valor Glosado` (total glosado)

---

### FURIPS1 (`.txt`, sin encabezados, 102 campos separados por coma)
Campos clave (índice 0-based):
- Índice `2` = `numero_factura`
- Índice `81` = `fecha_egreso` (formato DD/MM/AAAA)
- Índice `96` = `total_facturado_quirurgicos`
- Índice `97` = `total_reclamado_quirurgicos`

---

### FURIPS2 (`.txt`, sin encabezados, **exactamente 9 campos** separados por coma)

| Índice | Campo | Descripción |
|---|---|---|
| 0 | `numero_factura` | ID de la factura |
| 1 | `numero_consecutivo` | Número de fila (enlace con Excel Hoja1 columna `Consecutivo Item`) |
| 2 | `tipo_servicio` | Tipo ADRES (valores 1-8; **`2` = quirúrgico**) |
| 3 | `codigo_servicio` | Código SOAT/ISS del servicio |
| 4 | `descripcion_elemento` | Descripción (máx 100 chars) |
| 5 | `cantidad` | Cantidad (0 para líneas padre quirúrgicas) |
| 6 | `valor_unitario` | Valor unitario |
| 7 | `valor_total_facturado` | Valor total facturado |
| 8 | `valor_total_reclamado` | Valor total reclamado 

---

## ESTRUCTURA QUIRÚRGICA ADRES (Sección 3.5)

Este es el patrón más crítico a identificar. Un procedimiento quirúrgico se representa como un **bloque de líneas contiguas**:

```
LINEA PADRE  → tipo=2, cantidad=0, valor_total=0, valor_reclamado=0
                descripcion = "[NOMBRE DEL PROCEDIMIENTO]"
                codigo = "[CODIGO_SOAT]"

LINEA HIJO 1 → descripcion = "[CODIGO_SOAT] HONORARIOS CIRUJANO GRUPO [NN]"
LINEA HIJO 2 → descripcion = "[CODIGO_SOAT] HONORARIOS ANESTESIA GRUPO [NN]"
LINEA HIJO 3 → descripcion = "[CODIGO_SOAT] HONORARIOS AYUDANTIA GRUPO [NN]"  (opcional)
LINEA HIJO 4 → descripcion = "[CODIGO_SOAT] DERECHOS DE SALA GRUPO [NN]"  (opcional)
LINEA HIJO 5 → descripcion = "[CODIGO_SOAT] MATERIALES GRUPO [NN]"  (opcional)
```

- `[CODIGO_SOAT]` es el código del procedimiento (padre e hijo comparten el mismo prefijo en la descripción)
- `[NN]` es el grupo quirúrgico con cero a la izquierda si es menor a 10 (ej. `01`, `02`, `12`)
- Las líneas hijo que no tienen valor se pueden omitir
- Los valores de cada línea hijo deben venir del tarifario ADRES o del FURIPS2 original

---

## TU TAREA DE ANÁLISIS

Estudia los archivos adjuntos y responde cada sección:

---

### SECCIÓN 1 — INVENTARIO DE FACTURAS

Para cada factura presente en el Excel:
1. Lista el `numero_factura`
2. Indica cuántas glosas FECR 2108 tiene en Hoja1
3. Muestra los valores de Hoja2: `Valor Reclamado`, `Valor Aprobado`, `Valor Glosado`
4. Calcula el porcentaje glosado: `Valor Glosado / Valor Reclamado * 100`
5. Clasifícala:
   - **GLOSA_TOTAL**: `Valor Aprobado = 0`
   - **GLOSA_PARCIAL**: `0 < Valor Aprobado < Valor Reclamado`
   - **SIN_GLOSA**: `Valor Aprobado = Valor Reclamado`

---

### SECCIÓN 2 — ANÁLISIS DEL FURIPS2 ORIGINAL

Para cada procedimiento quirúrgico (tipo_servicio = 2) que aparece en el Excel Hoja1:
1. Localiza en FURIPS2 las líneas correspondientes a ese `Consecutivo Item`
2. Identifica si existe estructura de bloque (Padre + Hijos) o si las líneas están desordenadas/incompletas
3. Registra los valores actuales en columnas 7 y 8

---

### SECCIÓN 3 — PATRÓN DE TRANSFORMACIÓN ESPERADA

Este es el núcleo del análisis. Para cada factura, compara el FURIPS2 actual contra el objetivo de conciliación del Excel y responde:

**a) Objetivo de conciliación:**
- ¿Se debe ajustar a `Valor Glosado` o a `Valor Reclamado`?
- ¿Qué columna del Excel define el valor objetivo para la columna 8 de FURIPS2?
- ¿Coincide la suma de los `valor_total_reclamado` (col 8) del FURIPS2 con el valor objetivo del Excel?

**b) Eliminación de líneas:**
- ¿Se eliminan líneas completas del FURIPS2 cuando una glosa es total (Valor Aprobado = 0)?
- ¿O se ponen a cero sus valores?
- ¿Se elimina también la línea padre cuando todos sus hijos son eliminados?

**c) Modificación de valores:**
- En glosas parciales, ¿cómo se distribuye el ajuste entre los hijos (cirujano/anestesia/ayudantía/sala/materiales)?
- ¿El nuevo `valor_total_reclamado` (col 8) de las líneas restantes es igual al `Valor Aprobado` o al `Valor Glosado`?
- ¿Se modifica también `valor_total_facturado` (col 7) o se deja igual?
- ¿Se modifica `valor_unitario` (col 6)?

**d) Renumeración de consecutivos:**
- Después de eliminar/modificar líneas, ¿se renumeran los `numero_consecutivo` (col 1)?
- Si se renumeran, ¿empiezan desde 1 o continúan el valor previo?

**e) Bloques quirúrgicos (tipo=2):**
- ¿Se construyen bloques Padre + Hijos desde cero, o se reutilizan las líneas existentes?
- ¿Cuándo existe una línea padre válida (tipo=2, valores=0) y cuándo hay que crearla?
- El Número de Grupo (`GRUPO NN`) en las descripciones, ¿de dónde se obtiene? ¿Del FURIPS2 original, del Excel, o calculado?

**f) Campos FURIPS1 96 y 97:**
- El campo 96 (`total_facturado_quirurgicos`) en FURIPS1, ¿corresponde a la suma de col 7 de las líneas tipo=2 del FURIPS2 resultante?
- El campo 97 (`total_reclamado_quirurgicos`), ¿corresponde a la suma de col 8 de las líneas tipo=2 del FURIPS2 resultante?

---

### SECCIÓN 4 — REGLAS INFERIDAS

Basándote en el análisis anterior, describe entre 5 y 15 reglas concretas del tipo:

```
REGLA N: [nombre corto]
Condición: [cuándo aplica esta regla]
Acción: [qué transformación exacta se hace al FURIPS2]
Ejemplo: [cita fila original → fila resultante]
```

Ejemplos de reglas esperadas (verifica si aplican):
- REGLA 1: "Eliminar bloque glosa total" — Condición: Valor Aprobado = 0 en Hoja1 → Acción: eliminar todas las líneas del bloque (padre e hijos) cuyo consecutivo_item coincida
- REGLA 2: "Ajustar valor reclamado glosa parcial" — Condición: 0 < Valor Aprobado < Valor Reclamado → Acción: actualizar col 8 con Valor Aprobado en la línea del cirujano
- REGLA 3: "Crear línea padre quirúrgica" — Condición: bloque tipo=2 sin línea padre → Acción: insertar tipo=2, cantidad=0, valor_total=0, valor_reclamado=0
- etc.

---

### SECCIÓN 5 — CASOS ESPECIALES Y ANOMALÍAS

Identifica cualquier caso que no encaje en las reglas generales:
- Facturas donde la suma del FURIPS2 resultante no cuadra con ningún valor del Excel
- Líneas con `Consecutivo Item = -1` en el Excel (aplica a toda la factura)
- Procedimientos repetidos (mismo código SOAT más de una vez)
- Líneas con tipo ≠ 2 que también se ajustan
- Descripciones que no siguen el formato estándar `[CODIGO_SOAT] HONORARIOS CIRUJANO GRUPO NN`

---

### SECCIÓN 6 — TABLA RESUMEN FINAL

Presenta una tabla con:

| Factura | Tipo Glosa | Suma F2 Original | Valor Objetivo Excel | Suma F2 Resultante | Cuadra? | Reglas Aplicadas |
|---|---|---|---|---|---|---|

---

## FORMATO DE RESPUESTA

- Usa tablas y listas numeradas
- Cita literalmente las líneas del FURIPS2 cuando sea relevante (formato: `campo0,campo1,...,campo8`)
- Si no puedes determinar una regla con certeza, indícalo con: `[INCIERTO - requiere más ejemplos]`
- Prioriza precisión técnica sobre explicaciones largas
- Al final, indica cuántos casos tienes y cuántos cuadran con las reglas inferidas

---

_Este prompt fue generado para el sistema AUDITOR_FURIPS_ADRES v2026. Los archivos ZIP de la carpeta `Analizar/` contienen los triplets Excel+FURIPS1+FURIPS2 para analizar._
