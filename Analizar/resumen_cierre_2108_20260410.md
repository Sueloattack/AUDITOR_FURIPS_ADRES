# Cierre de trabajo 2108 procedimientos - 2026-04-10

## Objetivo de esta iteración

Cerrar la ruta 2108 de procedimientos sin obtener falsos `SUBSANADO_FIRME` por alteración económica del FURIPS2 y sin reabrir roles no pagados cuando el glosado real ya venía colapsado a una sola línea visible.

## Qué se implementó

### 1. Blindaje económico por factura

En `services/glosa_2108_processor.py` se dejó la factura 2108 trabajando contra un baseline inmutable del reacondicionado.

- Se calcula el total económico base por factura antes de intentar cualquier rearmado.
- Cada simulación de reemplazo se valida contra ese baseline.
- Si el bloque propuesto deriva la economía, la glosa queda en `REQUIERE_REVISION` y no se escribe el cambio.
- Si al final de la factura el total no coincide, se revierte la factura al snapshot seguro.

### 2. Blindaje económico global del archivo

En `pipeline.py` se agregó un guardrail para todo el FURIPS2 final.

- Se resume el perfil económico del reacondicionado base por factura.
- Se calcula checksum global del perfil antes y después de la auditoría.
- Si cambia el total global o el checksum económico, el pipeline revierte todo el FURIPS2 al snapshot original seguro.

Esto evita publicar un archivo aparentemente "subsanado" pero económicamente distinto al reacondicionado de entrada.

### 3. Procesamiento 2108 por factura y no por glosa aislada

La ruta de `pipeline.py` agrupa glosas 2108 de procedimientos por factura y delega la resolución a `Glosa2108Processor.procesar_factura_procedimientos(...)`.

Eso permitió:

- tomar decisiones compartidas por bloque quirúrgico;
- resolver colisiones entre glosas hermanas de la misma factura;
- validar la economía a nivel de factura completa, no solo de una línea.

### 4. Rearmado visible desde evidencia real

Se consolidó `services/glosa_2108_procedimientos_rearmador.py` como motor de cluster/rearmado.

La ruta trabaja con dos estrategias seguras:

- cluster desde líneas reales del reacondicionado;
- fallback visible escalado desde evidencia original, pero ajustado exactamente al total vigente del reacondicionado.

La regla central quedó así:

- no inventar economía nueva;
- solo reutilizar o redistribuir evidencia visible si el total final queda exactamente igual.

### 5. Preservación de glosado unilínea

En `services/glosa_2108_processor.py` se agregó la detección de baseline glosado unilínea.

Cuando el reacondicionado para un procedimiento 2108 trae una única línea pagable, el bloque esperado colapsa a esa única línea y no se reabren automáticamente anestesia, ayudantía, sala o materiales.

Esto corrige el problema conceptual que estaba afectando casos como `FECR336418`.

### 6. Corte de contaminación entre glosas hermanas

También en `services/glosa_2108_processor.py` se corrigió la normalización para evitar contaminación cruzada entre glosas de la misma factura.

- Si la glosa menciona explícitamente un código físico `39xxx`, ese código manda.
- El `codigo_reemplazar_final` se vuelve a anclar al padre del Excel cuando la inferencia salta a otro procedimiento hermano.

Con eso cada glosa 2108 quedó amarrada a su propio componente visible y dejó de heredar decisiones de otra glosa vecina.

### 7. Script dirigido de validación

Se dejó `tmp/run_2108_dirigido.py` para ejecutar la batería enfocada sobre estas facturas:

- `FECR291024`
- `FECR291433`
- `FECR334455`
- `FECR334892`
- `FECR335867`
- `FECR336418`
- `FECR336687`
- `FECR338322`
- `FECR341628`
- `FERR1361`

## Resultado validado al cierre

Última corrida validada:

- `outputs/test_2108_dirigido_20260410_061133/`

Resultado global:

- `15/19` glosas quedaron en `SUBSANADO_FIRME`.

Casos confirmados relevantes:

- `FECR336418`: quedó corregida respetando estructura glosada real, solo padre en cero + línea pagable correspondiente, sin reabrir roles no pagados.
- `FECR336687`: pasó a `SUBSANADO_FIRME`.
- `FECR338322`: se mantiene firme.
- `FECR334892`, `FECR335867` y `FECR341628`: mejoraron con la ruta visible/segura.
- `FECR334455`: sigue bloqueada por validación estructural final.
- `FECR291433`: sigue bloqueada por deriva económica respecto al baseline.
- `FERR1361`: sigue en `NO_SUBSANABLE_AUTOMATICO`.

## Archivos clave tocados en esta línea

- `pipeline.py`
- `services/glosa_2108_processor.py`
- `services/glosa_2108_procedimientos_rearmador.py`
- `tmp/run_2108_dirigido.py`

## Posibles siguientes pasos

### Prioridad 1: FECR334455

Depurar por qué el bloque llega a economía segura pero falla la validación estructural final.

Hipótesis de trabajo:

- el cluster visible está encontrando evidencia parcial pero no deja el bloque contiguo o con cardinalidad final correcta;
- puede haber colisión entre líneas del mismo padre dentro de la factura.

### Prioridad 2: FECR291433

Resolver la pérdida económica detectada (`1046100 -> 869600`).

Hipótesis de trabajo:

- el bloque base visible tomado del reacondicionado no representa todos los componentes que hoy sostienen el total;
- el fallback escalado necesita elegir otra línea base o proteger más códigos vecinos.

### Prioridad 3: semántica del reporte

Refinar los textos de detalle para distinguir explícitamente entre:

- bloque completo rearmado;
- baseline glosado unilínea preservado;
- fallback visible escalado.

Hoy la estructura final ya es más segura, pero el texto de algunas reglas todavía no refleja con precisión cuál de esas rutas fue la que cerró la glosa.

### Prioridad 4: ampliar la batería dirigida

Tomar los patrones que ya funcionaron en `FECR336418`, `FECR336687` y `FECR338322` y probarlos contra un subconjunto adicional de `REQUIERE_REVISION` 2108 antes de liberar un barrido más grande.

## Conclusión de esta parada

La ruta 2108 quedó significativamente más segura que al inicio de la iteración:

- sin deriva económica silenciosa por factura;
- sin deriva económica silenciosa global;
- sin reapertura automática de roles ya no pagados;
- con validación dirigida reproducible.

El cierre natural siguiente es atacar `FECR334455` y `FECR291433`, porque son los dos casos recuperables que más valor aportarían al porcentaje final de firmeza.