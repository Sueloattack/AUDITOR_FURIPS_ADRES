# Como funciona la auditoria en este proyecto

## Vision general

La auditoria no arranca sobre los FURIPS originales crudos desde la web. El flujo operativo vigente es:

1. Se cargan Excel ADRES, FURIPS1, FURIPS2 y carpeta de facturas.
2. Se ejecuta el reacondicionamiento previo.
3. La auditoria corre sobre los FURIPS reacondicionados.
4. Se generan FURIPS corregidos y un reporte Excel.

En la API esto esta forzado: `POST /api/process/<job_id>` solo corre si el job ya esta en estado `reacondicionado`.

## Entradas reales de la auditoria

La auditoria recibe estas entradas:

- Excel ADRES con Hoja1 y Hoja2.
- FURIPS1 reacondicionado.
- FURIPS2 reacondicionado.
- Carpeta de facturas PDF para OCR cuando existe soporte fisico.

Aunque el pipeline puede ejecutarse por script con cualquier archivo, en el flujo web oficial toma como base los archivos guardados por el reacondicionamiento.

## Donde vive la logica

- `pipeline.py`: orquestador principal.
- `services/excel_reader.py`: lectura y normalizacion del Excel.
- `services/glosa_router.py`: registro de glosas soportadas y prompts.
- `services/glosa_2103_fechas_processor.py`: ruta deterministica para 2103.
- `services/glosa_tipo_servicio_processor.py`: manejo de 2110 y de 2108 no procedimientos.
- `services/glosa_2108_processor.py`: ruta fuerte para 2108 procedimientos.
- `services/ocr_service.py`: busqueda de PDF y OCR.
- `services/ai_extractor.py`: extraccion y auditoria con IA.
- `services/surgical_writer.py`: reemplazo de bloques en FURIPS2.

## Paso a paso del pipeline

### 1. Carga del Excel

El pipeline lee el Excel con `leer_excel_glosas(ruta_excel, solo_quirurgicas_2108=False)`.

Eso significa que la auditoria carga todas las glosas del Excel y luego filtra solo las que el sistema soporta actualmente.

Glosas soportadas hoy:

- `2103`
- `2108`
- `2110`

Las glosas no soportadas se omiten y se registran en logs.

### 2. Carga de los FURIPS y snapshot base

Se cargan completos FURIPS1 y FURIPS2.

Antes de modificar FURIPS2, el pipeline guarda un snapshot economico base del archivo recibido. Ese snapshot incluye:

- total global
- total por factura
- checksum economico por factura

Ese snapshot sirve como blindaje final para evitar que la auditoria dañe la economia del reacondicionado base.

### 3. Agrupacion especial de glosas 2108 procedimientos

Antes de recorrer una por una las glosas, el pipeline identifica las glosas `2108` cuyo `tipo_elemento` es `procedimientos`.

Esas glosas no se procesan aisladas. Se agrupan por factura para reconstruir el bloque quirurgico completo de una sola vez.

Esto evita tratar cada glosa 2108 como una correccion individual que rompa el bloque.

## Rutas de procesamiento por tipo de glosa

### Glosa 2103

La `2103` no depende de IA para decidir la correccion principal.

Hace esto:

1. Analiza la anotacion del Excel.
2. Detecta si habla de fecha de ingreso o egreso.
3. Busca una fecha soporte explicita en el texto.
4. Si la evidencia es suficiente, corrige el campo correspondiente en FURIPS1.
5. Si la evidencia no es firme, deja la glosa en revision.

Estados tipicos:

- `SUBSANADO_FIRME`
- `REQUIERE_REVISION`
- `IGNORAR_FUERA_DE_ALCANCE`

### Glosa 2110 y glosa 2108 no procedimientos

Estas glosas pasan por `GlosaTipoServicioProcessor`.

La idea de esta ruta es corregir el tipo de servicio de una linea puntual en FURIPS2.

Hace esto:

1. Busca la linea candidata en FURIPS2.
2. Intenta inferir el tipo correcto con descripcion del elemento, tipo de elemento y texto de glosa.
3. Si encuentra una unica linea y un tipo destino confiable, cambia el tipo.
4. Si no hay match unico o no se puede inferir el tipo, deja el caso en revision.

### Glosa 2108 procedimientos

Esta es la ruta mas compleja y mas importante del sistema.

No intenta solo cambiar una linea. Intenta reconstruir el bloque quirurgico correcto conservando la economia del reacondicionado base.

El flujo real es este:

1. Agrupa todas las glosas 2108 procedimientos de la factura.
2. Toma las lineas de la factura en FURIPS2 actual y en FURIPS2 base.
3. Busca la factura fisica PDF si existe.
4. Si encuentra PDF, ejecuta OCR Vision y guarda el resultado en cache.
5. Construye un contexto enriquecido con:
   - texto de las glosas
   - lineas del medio magnetico
   - resumen del OCR fisico
6. Usa IA para extraer o reconciliar:
   - codigo padre SOAT
   - codigo honorario
   - codigo a reemplazar
   - evidencia y fuentes
7. Normaliza la extraccion con reglas de negocio y consultas a BD.
8. Clasifica el caso y decide si puede rearmarse automatico o si exige revision.
9. Si puede avanzar, arma el bloque esperado y resuelve ambiguedades.
10. Intenta rearmar el bloque desde lineas reales del reacondicionado y, si hace falta, con apoyo del rearmador de procedimientos.
11. Reemplaza solo la factura afectada dentro de FURIPS2.
12. Registra el resultado por cada glosa de esa factura.

Reglas importantes que aplica esta ruta:

- el soporte fisico tiene prioridad sobre el magnetico cuando hay conflicto
- el codigo padre SOAT no debe confundirse con un honorario `39xxx`
- si la IA invierte padre y honorario, se normaliza
- si solo aparece el honorario, se intenta recuperar el padre por BD y tarifa
- si el bloque final no conserva la economia del reacondicionado, no se compromete el cambio

Estados tipicos en 2108:

- `SUBSANADO`
- `SUBSANADO_FIRME`
- `SUBSANADO_DEBIL`
- `REQUIERE_REVISION`
- `NO_SUBSANABLE_AUTOMATICO`

## 2108 procedimientos en detalle

Esta glosa se trabaja por factura completa, no por linea aislada.

La razon es simple: una glosa 2108 de procedimientos casi nunca afecta un solo codigo. Normalmente afecta un bloque quirurgico que debe quedar consistente en padre SOAT, honorario cirujano y componentes asociados.

### Modulos que intervienen en 2108

- `pipeline.py`: detecta que la glosa es `2108` de `procedimientos`, agrupa por factura y dispara la ruta fuerte.
- `services/ocr_service.py`: busca el PDF y extrae texto util e imagenes utiles con OCR Vision.
- `services/ai_extractor.py`: le pide a OpenAI una reconciliacion estructurada de padre, honorario y codigo a reemplazar.
- `services/glosa_2108_processor.py`: decide si el caso se puede resolver, normaliza codigos, construye el bloque esperado y valida el resultado.
- `services/glosa_2108_procedimientos_rearmador.py`: clasifica lineas reales de la factura, arma clusters por bloque y roles, y reconstituye el bloque.
- `services/surgical_writer.py`: hace la escritura final del bloque reemplazando lineas en FURIPS2.
- `database/db_connector.py`: aporta honorarios, tarifas, renombres y codigos de grupo.

### Flujo exacto de 2108

La secuencia real es esta:

1. `pipeline.py` detecta que la glosa aplica a `2108` y `tipo_elemento=procedimientos`.
2. Agrupa todas las glosas 2108 de la factura.
3. Busca el PDF fisico con `buscar_pdf_factura()`.
4. Si el PDF existe, ejecuta `extraer_datos_factura_vision()`.
5. Construye un texto enriquecido con:
   - glosas de la factura
   - lineas FURIPS2 actuales de la factura
   - resumen OCR del fisico
6. `Glosa2108Processor.procesar_factura_procedimientos()` extrae y normaliza la decision.
7. Se construye el bloque esperado por grupo quirurgico.
8. El rearmador clasifica lineas reales del reacondicionado por roles y grupo.
9. Se arma un cluster por bloque.
10. Se reescribe la factura en FURIPS2 con padre y componentes consistentes.
11. Se registra el estado por cada glosa del grupo.
12. Al final, el guardrail economico global verifica que el FURIPS2 final no rompa la economia base.

### Como entra OCR Vision en 2108

El OCR no se usa para escribir directamente el FURIPS. Se usa para enriquecer el contexto de decision.

La funcion clave es `extraer_datos_factura_vision()` en `services/ocr_service.py`.

Hace esto:

1. Extrae texto digital util del PDF hasta antes de la seccion DIAN/CUFE.
2. Convierte paginas utiles del PDF en imagenes base64.
3. Envia texto e imagenes al modelo Vision.
4. Pide JSON con:
   - numero de factura
   - paciente
   - `TABLA_DE_ITEMS`

Snippet real simplificado:

```python
def extraer_datos_factura_vision(pdf_path: str) -> Dict:
   texto_plano = extraer_texto_pdf(pdf_path, max_pages=None, stop_before_dian=True)
   imgs_b64 = convert_pdf_to_base64_images(pdf_path, max_pages=None, stop_before_dian=True)

   content = [{
      "type": "text",
      "text": "Extrae los datos clinico-facturables utiles..."
   }]

   if texto_plano:
      content.append({
         "type": "text",
         "text": f"TEXTO DIGITAL UTIL...\n\n{texto_plano}",
      })

   for b64 in imgs_b64:
      content.append({
         "type": "image_url",
         "image_url": {
            "url": f"data:image/jpeg;base64,{b64}",
            "detail": "high",
         }
      })
```

En el pipeline, ese OCR se reduce a un resumen de items para no saturar tokens. No se manda toda la factura sin control.

### Como se construye el contexto para IA

El pipeline crea un texto enriquecido por factura. La idea no es preguntarle a la IA solo por la glosa, sino por la glosa mas el medio magnetico mas el soporte fisico.

Snippet real simplificado de `pipeline.py`:

```python
texto_enriquecido = (
   f"TEXTO GLOSAS 2108 PROCEDIMIENTOS DE LA FACTURA {factura}:\n{texto_glosas}\n\n"
   f"MEDIO MAGNETICO (Lineas Facturadas):\n{lineas_factura_str}"
   f"{datos_pdf_str}"
)
```

Eso significa que la IA ve tres universos al tiempo:

- lo que ADRES gloso
- lo que dice el FURIPS reacondicionado
- lo que muestra el soporte fisico

### Que le pide exactamente la IA

La IA no recibe una pregunta libre. Se le obliga a responder JSON estructurado.

Campos principales esperados:

- `codigo_soat_padre`
- `codigo_a_reemplazar`
- `codigo_honorario_cobrado`
- `fuente_padre`
- `fuente_honorario`
- `evidencia_padre`
- `evidencia_honorario`
- `confianza`
- `notas`

Snippet real simplificado de `services/ai_extractor.py`:

```python
def extraer_codigos_con_ia(texto_glosa: str, config_glosa: ConfigGlosa) -> dict:
   response = cliente.chat.completions.create(
      model=config.OPENAI_MODEL,
      messages=[
         {"role": "system", "content": config_glosa.prompt_sistema},
         {"role": "user", "content": prompt_usuario},
      ],
      response_format={"type": "json_object"},
      temperature=0.0,
      max_completion_tokens=300,
   )
```

### Que hace `Glosa2108Processor`

Este modulo es el cerebro de la ruta 2108.

Su trabajo no es solo aceptar lo que dijo la IA. Hace varias capas de control:

1. Extrae la primera hipotesis de padre y honorario.
2. Normaliza inversiones padre/honorario.
3. Si la IA devuelve solo un `39xxx`, intenta recuperar el SOAT padre por base de datos y tarifa.
4. Construye un `ExpectedBlock2108`.
5. Resuelve ambiguedades si hay varios bloques compatibles en la factura.
6. Llama al rearmador para reconstruir el bloque con lineas reales.
7. Si el resultado no es firme o rompe economia, deja el caso en revision.

Snippet real simplificado:

```python
resultado_factura = procesador_2108.procesar_factura_procedimientos(
   glosas_factura,
   texto_enriquecido,
   texto_fisico,
   todas_filas_f2_original,
   todas_filas_f2,
   año,
)
```

### Como se crean los grupos y roles del bloque

Aqui esta el punto mas importante de tu pregunta.

El sistema no crea un bloque solo por ver un codigo SOAT. Lo crea con una combinacion de:

- `parent_code`
- `honorario_cirujano`
- `grupo_quirurgico`
- `roles_observados`
- `codigos_observados`
- porcentajes y valores esperados

En `services/glosa_2108_procedimientos_rearmador.py`, la clasificacion de lineas reales parte de los bloques resueltos y busca candidatos dentro de la factura.

Para eso usa:

- codigos ancla del bloque
- grupo quirurgico
- tarifas del honorario
- renombres de codigos

Snippet real simplificado:

```python
for block in resolved_blocks:
   honorario = str(getattr(block, "honorario_cirujano", "") or "").strip()
   grupo = str(getattr(block, "grupo", "") or "").strip()
   anchor_codes.add(str(getattr(block, "parent_code", "") or "").strip())
   anchor_codes.add(honorario)
   anchor_codes.update(
      str(codigo or "").strip()
      for codigo in dict(getattr(block, "codigos_observados", {}) or {}).values()
      if str(codigo or "").strip()
   )
```

Despues clasifica lineas candidatas por rol. Los roles que maneja esta ruta son:

- `cirujano`
- `anestesia`
- `ayudantia`
- `sala`
- `materiales`

Y los ordena con una prioridad fija:

```python
ROLE_ORDER = {
   "cirujano": 1,
   "anestesia": 2,
   "ayudantia": 3,
   "sala": 4,
   "materiales": 5,
}
```

### Como decide que linea pertenece a cada rol

El rearmador usa varias senales al tiempo:

- si el codigo coincide con el padre, honorario o codigos observados
- si el codigo pertenece al grupo quirurgico
- si el valor coincide con el porcentaje esperado segun la tarifa
- si la linea esta cerca de otras lineas ancla del mismo bloque

No es solo un `if codigo == X`. Es una seleccion con score.

Conceptualmente funciona asi:

```python
candidate_role = self._resolve_role_for_block(candidate, resolved_block, tarifa)
score = self._score_candidate_for_role(candidate, role, resolved_block, tarifa, anchor_indices)
if score < 25:
   continue
```

### Como se rearma el bloque final

Una vez el cluster esta listo, el rearmador genera un bloque estructurado ADRES. El padre queda en cero y luego vienen los hijos con rol y descripcion normalizada.

El bloque sale con esta forma conceptual:

```text
PADRE SOAT XXXXX | cantidad 0 | valor 0
HONORARIOS CIRUJANO
HONORARIOS ANESTESIA
HONORARIOS AYUDANTIA
DERECHOS DE SALA
MATERIALES
```

En `services/glosa_2108_procedimientos_rearmador.py` se ve asi:

```python
rows: List[List[str]] = [
   [factura, str(consec), "2", parent_code, desc_padre[:100], "0", "0", "0", "0"]
]
```

Y en `services/surgical_writer.py` tambien existe la ruta que reorganiza bloques a partir de lineas quirurgicas originales, clasificando categorias como `esp`, `ane`, `ayu`, `sal`, `mat`.

### Interaccion exacta entre modulos en 2108

La cadena real de llamadas es, en terminos practicos, esta:

```python
pipeline.py
  -> _construir_contexto_factura_2108()
  -> ocr_service.buscar_pdf_factura()
  -> ocr_service.extraer_datos_factura_vision()
  -> glosa_2108_processor.procesar_factura_procedimientos()
      -> ai_extractor.extraer_codigos_con_ia()
      -> normalizacion con DB
      -> build expected block
      -> resolve expected block
      -> glosa_2108_procedimientos_rearmador.clasificar_lineas_factura()
      -> glosa_2108_procedimientos_rearmador.construir_cluster_para_bloque()
      -> glosa_2108_procedimientos_rearmador.rearmar_bloque_desde_cluster()
      -> surgical_writer.reemplazar_lineas_en_furips2()
  -> registro de resultado por glosa
  -> guardrail economico global
```

### Validacion final especifica de 2108

La ruta 2108 no se da por buena solo porque la IA propuso un padre correcto.

Se valida ademas que:

1. el bloque tenga estructura consistente
2. el padre y el honorario no esten invertidos
3. los codigos correspondan al grupo esperado
4. el resultado no choque con otros bloques de la factura
5. la economia del bloque no cambie de forma insegura

Si algo de eso falla, el caso se queda en `REQUIERE_REVISION` o `NO_SUBSANABLE_AUTOMATICO`.

### Auditoria IA del resultado final

En algunas rutas, ademas de la validacion algoritmica, se usa una auditoria final con IA sobre lineas originales vs lineas resultantes.

Snippet real simplificado:

```python
res_ia = auditar_resultado_final(
   glosa.descripcion,
   lineas_fact_antes,
   lineas_fact_despues,
   expected_parent=codigo_soat,
   expected_honorario=codigo_honorario,
)
```

La IA revisora no reemplaza la logica de negocio. Funciona como segunda opinion para validar que el padre SOAT y el honorario cirujano realmente quedaron visibles en la salida.

### Que significa "crear por grupos cada codigo SOAT con sus honorarios"

En este proyecto significa esto:

1. detectar el `padre SOAT` correcto de la factura o del soporte fisico
2. recuperar el `honorario cirujano` correcto
3. identificar el `grupo quirurgico` al que pertenece el bloque
4. reconocer los roles observables del bloque
5. buscar lineas reales compatibles dentro del reacondicionado
6. reconstruir el bloque final con padre, cirujano y componentes en el orden esperado

No significa inventar un bloque desde cero en todos los casos. La prioridad es usar lineas reales del reacondicionado y solo escalar a reconstrucciones mas agresivas cuando la evidencia lo permite.

### Que modulo manda sobre que cosa en 2108

- `ocr_service.py` manda sobre la lectura fisica del PDF.
- `ai_extractor.py` manda sobre la primera extraccion semantica de codigos.
- `db_connector.py` manda sobre grupos, tarifas, renombres y relaciones honorario-SOAT.
- `glosa_2108_processor.py` manda sobre la decision final del caso.
- `glosa_2108_procedimientos_rearmador.py` manda sobre la seleccion de lineas reales y reconstruccion por cluster.
- `surgical_writer.py` manda sobre la escritura estructural del bloque en FURIPS2.
- `pipeline.py` manda sobre la orquestacion, trazabilidad y blindaje economico final.

## Deduccion de repetidos

El pipeline evita reprocesar el mismo bloque cuando varias glosas apuntan a la misma combinacion de codigos dentro de una factura.

Si una glosa repetida llega sobre un bloque ya resuelto, reutiliza el resultado previo y la marca como repetida en el reporte.

## Uso de OCR e IA

La auditoria no manda siempre todo a IA de forma ciega.

Usa una mezcla de reglas, OCR, BD e IA:

- OCR: solo si existe el PDF de la factura.
- BD: para honorarios, grupos quirurgicos, tarifas, renombres y recuperacion de padres SOAT.
- IA: para extraer codigos, reconciliar magnetico vs fisico y, en algunos casos, auditar el resultado final.

La IA se usa con prompts especializados definidos en `services/glosa_router.py`.

## Validaciones internas

### Validacion por glosa o por bloque

Cada ruta devuelve un estado detallado y una justificacion.

En 2108 procedimientos la validacion es mas estricta porque se trabaja por bloque completo.

### Guardrail economico global

Al final de toda la auditoria, el pipeline recalcula el resumen economico de FURIPS2 resultante y lo compara contra el snapshot del FURIPS2 reacondicionado que entro.

Si cambia el perfil economico global del archivo:

- se registra un error critico
- se informa la diferencia por factura
- el sistema revierte FURIPS2 al snapshot seguro de entrada

Esto significa que la auditoria no puede dejar un FURIPS2 final economicamente inconsistente frente al reacondicionado base.

## Salidas de la auditoria

Cuando el pipeline termina, genera:

- `FURIPS1_corregido_<job_id>.txt`
- `FURIPS2_corregido_<job_id>.txt`
- `reporte_auditoria_<job_id>.xlsx`

Tambien devuelve un resumen con:

- facturas procesadas
- glosas analizadas
- glosas exitosas
- glosas fallidas
- lineas corregidas
- errores de validacion
- duracion

## Que significa "auditar bien" en este proyecto

En este sistema, auditar bien no significa solo cambiar un codigo.

Significa que al final se cumplan todas estas condiciones:

1. La glosa esta soportada por una ruta conocida.
2. La correccion respeta el soporte fisico cuando existe.
3. El FURIPS corregido conserva la estructura esperada del bloque o de la linea.
4. El resultado queda trazado en reporte y logs.
5. FURIPS2 no rompe la economia del reacondicionado base.

## Resumen corto del flujo operativo

La secuencia completa real es:

1. Upload de archivos.
2. Reacondicionamiento previo.
3. Auditoria sobre reacondicionado.
4. Correccion por glosa segun ruta especializada.
5. Blindaje economico global.
6. Exportacion de FURIPS corregidos y reporte.

## Archivos clave para mantener o extender la auditoria

- `app.py`: controla el orden web `reacondicionar -> auditar`.
- `pipeline.py`: decide que ruta usa cada glosa y consolida salidas.
- `services/glosa_2108_processor.py`: nucleo del bloque quirurgico.
- `services/glosa_2103_fechas_processor.py`: correcciones deterministicas de fechas.
- `services/glosa_tipo_servicio_processor.py`: correcciones de tipo de servicio.
- `services/glosa_router.py`: catalogo de glosas soportadas.
- `services/furips_reacondicionador.py`: base economica y depuracion previa a la auditoria.
