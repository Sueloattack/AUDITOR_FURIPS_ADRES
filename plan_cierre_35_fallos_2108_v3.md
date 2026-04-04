# Plan de cierre para los 35 fallos de 2108

## Objetivo de este documento

Este documento resume cómo interpretar los **35 casos fallidos** de tu última corrida de 2108 y qué cambios debes hacer para:

1. bajar los `REQUIERE_REVISION`,
2. convertir más `SUBSANADO_DEBIL` en `SUBSANADO_FIRME`,
3. evitar falsos positivos,
4. y responder correctamente en casos como **FERR1498**, donde el físico contradice la reconstrucción.

---

# Resumen ejecutivo

## Hallazgo principal

Los 35 fallos **no son 35 problemas totalmente distintos**.

Se agrupan en **4 familias reales de error**:

1. **Padre equivocado por competencia entre varios bloques**
2. **Padre vacío o mal formado**
3. **Duplicidad lógica del bloque**
4. **Casos ya correctos que se quedan en REQUIERE_REVISION por política de cierre**

## Hallazgo más importante

El problema más grave **no es la IA**.

El problema más grave es que el sistema todavía intenta reconstruir bloques en casos que deberían:

- abortarse,
- degradarse a revisión,
- o clasificarse como **NO_SUBSANABLE_AUTOMATICO**.

---

# FERR1498: decisión correcta de sistema

## Diagnóstico

Estoy de acuerdo contigo: **FERR1498 fue error del sistema**.

Tu pipeline sigue intentando subsanar aunque el físico contradice el bloque reconstruido.

Los patrones que aparecen ahí son:

- el sistema mantiene o reinserta componentes que el físico no respalda;
- deja padres duplicados;
- deja bloques inconsistentes;
- o conserva conceptos que son precisamente la causa de la glosa.

## Ejemplos del problema

En FERR1498 aparecen casos como estos:

- se mantiene o reinserta `HABITACION BIPERSONAL` aunque el físico no lo registra;
- se deja `SUERO ORINA Y OTROS` en `0/0/0`, pero eso no corrige la discrepancia;
- se duplican padres como `16363`, `19749`, `38132`;
- sobreviven componentes cruzados de ayudantía/anestesia/materiales.

## Regla que debe implementar tu sistema

### Regla maestra
**NO_RECONSTRUIR_SI_EL_FISICO_LO_NIEGA**

Si el físico:

- no trae el procedimiento,
- no trae el componente,
- o contradice frontalmente el bloque reconstruido,

entonces el sistema debe:

- **no inyectar**
- **no conservar**
- **no inventar**
- y marcar el caso como:

```text
NO_SUBSANABLE_AUTOMATICO
```

## Respuesta que debería dar el sistema en estos casos

```text
NO SUBSANABLE AUTOMÁTICAMENTE:
El soporte físico no respalda los ítems/componentes presentes en el magnético
o en la reconstrucción propuesta. Persisten discrepancias estructurales entre
físico y bloque reconstruido, por lo que no se debe corregir automáticamente.
```

## Conclusión para FERR1498

FERR1498 **no es un caso para “seguir intentando reconstruir”**.  
Es un caso para:

- detectar contradicción del físico,
- cortar la reconstrucción,
- y responder con salida negativa controlada.

---

# Las 4 familias reales de fallo

## 1. Padre equivocado por competencia entre varios bloques

## Qué pasa
El sistema sí reconstruye algo, pero se lo asigna al **padre incorrecto**.

## Síntomas típicos
- mismo grupo quirúrgico en varios padres posibles;
- mismo honorario compitiendo entre varios padres;
- el físico nombra un procedimiento, pero el sistema escoge otro del mismo grupo;
- la BD arrastra al caso hacia el honorario/padre normativo, aunque el físico apunte a otro.

## Ejemplos típicos
- FECR281881
- FECR334719
- FECR336418

## Regla que falta

### Regla A1 — Prioridad real de decisión del padre
Cuando haya varios padres compatibles, el orden correcto debe ser:

1. **padre explícito en físico**
2. **padre explícito en Excel**
3. **padre existente en FURIPS original**
4. **BD como último desempate**

## Regla A2 — El honorario no puede migrar libremente
Si un honorario es compatible con varios padres del mismo grupo, **no** lo debes mover de bloque solo porque el grupo coincide.

Debes exigir:

- evidencia física,
- o ancla de factura original,
- o coincidencia estructural fuerte.

## Qué debes cambiar
Antes de reconstruir, agrega una etapa de desambiguación:

```python
tipo_caso = clasificar_2108(...)
```

Y si hay competencia entre varios padres:

```python
if multiples_padres_compatibles and no_hay_evidencia_fuerte:
    return REQUIERE_REVISION_MANUAL
```

---

## 2. Padre vacío o mal formado

## Qué pasa
El sistema genera el honorario, pero:

- el padre queda vacío,
- o se inyecta mal,
- o intenta tratar como padre algo que no lo es realmente.

## Casos claros
- FERR1337
- FERR1361
- varios subcasos de FERR1498

## Diagnóstico real
Aquí tu pipeline está metiendo en el flujo 2108 quirúrgico estándar códigos que en realidad son:

- derechos de sala,
- anestesia,
- ayudantía,
- materiales,
- o componentes administrativos.

Y luego intenta reconstruir un padre para ellos como si fueran procedimientos padre quirúrgicos clásicos.

## Regla que debes implementar

### Regla B1 — Nunca reconstruir si el padre está vacío

```python
if not codigo_padre or str(codigo_padre).strip() == "":
    return NO_SUBSANABLE_AUTOMATICO
```

## Regla B2 — Nunca tratar componentes como padre
Si el supuesto “padre” es uno de estos tipos de componente:

- `39201`
- `39202`
- `39121`
- `39111`
- `39304`
- `39108`

entonces no debe entrar al writer quirúrgico estándar.

### Debe ir a una ruta especial:
- revisión manual,
- o no subsanable automático,
- o una ruta de glosa no quirúrgica.

## Qué debes cambiar
Crear una compuerta explícita antes del writer:

```python
if codigo_padre_es_componente(codigo_padre):
    return NO_SUBSANABLE_AUTOMATICO
```

---

## 3. Duplicidad lógica del bloque

## Qué pasa
El bloque queda aparentemente bien, pero:

- el padre aparece más de una vez,
- el honorario aparece más de una vez,
- se reutilizan líneas entre bloques,
- sobreviven componentes viejos,
- o el mismo bloque se reconstruye dos veces.

## Casos típicos
- FECR281881
- FECR334313
- varios subcasos de FERR1498

## Diagnóstico real
Tu writer está permitiendo que la misma evidencia alimente más de un bloque, o que un bloque ya generado no bloquee reconstrucciones posteriores.

## Regla que debes implementar

### Regla C1 — Consumo único por bloque
Cada glosa 2108 debe producir una entidad única:

```python
BlockKey = (factura, padre_final, honorario_final, grupo_quirurgico, anchor_fisico)
```

Y luego:

- si ese bloque ya existe, no lo vuelvas a crear;
- si una línea original ya fue consumida por un bloque, no puede aparecer en otro;
- si un padre ya fue inyectado para ese anchor, no vuelvas a insertar otro.

## Regla C2 — Validación de cardinalidad
Después de reconstruir:

- debe haber **1 padre** por bloque,
- debe haber **1 honorario cirujano** por bloque,
- si hay más, el estado no puede ser subsanado.

## Regla C3 — Reemplazo por índice, no por coincidencia amplia
No borres por “parecidos” de código.  
Borra por **índices exactos** del bloque detectado.

Debes guardar:

```python
indices_originales_del_bloque = [...]
```

y reemplazar usando esos índices.

---

## 4. Casos ya correctos que quedan en REQUIERE_REVISION

## Qué pasa
La reconstrucción ya está bien, incluso la auditoría IA la valida, pero el estado final se queda en revisión.

## Casos típicos
- FECR333217
- FECR334792
- FECR334892
- FECR335242

## Diagnóstico real
Esto no es un fallo de reconstrucción.  
Es un fallo de **política de cierre del estado**.

## Regla que debes implementar

### Regla D1 — Promoción automática de revisión validada
Si se cumplen las dos condiciones:

1. la auditoría IA valida el bloque,
2. la validación estructural fuerte también valida,

entonces:

```python
estado_final = SUBSANADO_FIRME
```

o al menos:

```python
estado_final = SUBSANADO_DEBIL
```

pero **no** debe quedarse en `REQUIERE_REVISION`.

## Conclusión
Esta sola regla te va a bajar varios “fallidos” sin tocar la reconstrucción.

---

# Por qué tienes tantos SUBSANADO_DEBIL

## Diagnóstico

La mayoría de los `SUBSANADO_DEBIL` vienen acompañados de esta regla:

```text
CREAR_CIRUJANO_SINTETICO
```

Eso no significa necesariamente que estén mal.  
Significa que tu sistema hoy castiga como “débil” cualquier caso donde el cirujano fue reconstruido y no recuperado directamente del magnético.

## Qué debes hacer

Debes introducir una promoción basada en evidencia.

### Promover a SUBSANADO_FIRME si se cumple:
1. padre validado por físico o Excel
2. grupo quirúrgico validado por BD
3. honorario normativo consistente con el grupo
4. bloque contiguo
5. sin duplicidades
6. sin líneas viejas conflictivas sobrevivientes

## Regla nueva

```python
if linea_cirujano_es_sintetica and evidencia_total_es_fuerte:
    estado_final = SUBSANADO_FIRME
```

Con eso dejas de llamar “débil” a casos que realmente quedaron bien.

---

# Qué debes cambiar en el flujo, paso a paso

## Paso 1 — Clasificar el tipo de caso antes de reconstruir

Antes de hacer cualquier reconstrucción, clasifica el caso:

- `RECONSTRUCCION_DIRECTA`
- `RECONSTRUCCION_SINTETICA_SEGURA`
- `AMBIGUO_ENTRE_BLOQUES`
- `FISICO_CONTRADICE_RECONSTRUCCION`
- `NO_SUBSANABLE_AUTOMATICO`

## Beneficio
Dejas de meter todos los casos en el mismo writer.

---

## Paso 2 — Bloquear reconstrucción cuando no hay padre válido

### Regla mínima obligatoria

```python
if not codigo_padre:
    return NO_SUBSANABLE_AUTOMATICO
```

### Regla adicional
Si el “padre” empieza por `39` o es un componente administrativo, también debes bloquear.

---

## Paso 3 — Hacer que el físico mande de verdad

Hoy en varios casos se ve que el sistema dice “PRIORIZAR_FISICO_SOBRE_MAGNETICO”, pero en la práctica sigue conservando o creando algo incompatible con el físico.

## Regla correcta
Si el físico contradice la reconstrucción:

- gana el físico,
- aunque la BD diga otra cosa,
- y aunque el writer pueda producir un bloque formalmente bonito.

---

## Paso 4 — Consumir la evidencia una sola vez

Debes impedir que:
- un padre se use en dos bloques,
- un honorario se reaproveche,
- o una línea vieja sobreviva y vuelva a mezclarse.

---

## Paso 5 — Separar “sintético seguro” de “sintético riesgoso”

No todo `CREAR_CIRUJANO_SINTETICO` debería implicar debilidad.

## Sintético seguro
- padre claro,
- grupo claro,
- físico/Excel lo respaldan,
- bloque limpio.

Resultado:
- `SUBSANADO_FIRME`

## Sintético riesgoso
- padre dudoso,
- conflicto entre bloques,
- físico ambiguo,
- duplicidad.

Resultado:
- `SUBSANADO_DEBIL`
o
- `REQUIERE_REVISION`

---

## Paso 6 — Promover automáticamente revisiones ya validadas

Si IA + validador fuerte dicen que quedó bien, promuévelo.

---

## Paso 7 — Crear una salida nueva: NO_SUBSANABLE_AUTOMATICO

Hoy te faltan estados intermedios.  
Te recomiendo estos:

- `SUBSANADO_FIRME`
- `SUBSANADO_DEBIL`
- `REQUIERE_REVISION`
- `NO_SUBSANABLE_AUTOMATICO`
- `NO_SUBSANADO`
- `ERROR_RECONSTRUCCION`

## Cuándo usar NO_SUBSANABLE_AUTOMATICO
- padre vacío,
- padre componente,
- físico contradice el bloque,
- no hay evidencia suficiente para reconstrucción segura.

---

# Qué hacer específicamente con FERR1498

## Regla FERR1498-generalizable
Si el físico no soporta los ítems que el sistema está tratando de mover o recrear:

```python
estado = NO_SUBSANABLE_AUTOMATICO
```

## No hacer esto
- no seguir creando líneas porque “cuadran estructuralmente”;
- no dejar que la IA te convenza solo porque reconoce padre + honorario;
- no conservar componentes glosados si el físico no los registra.

## Sí hacer esto
- marcar contradicción del físico,
- detener la reconstrucción,
- reportar la razón exacta.

---

# Pseudocódigo recomendado

## 1. Clasificación previa

```python
def clasificar_2108(glosa, codigo_padre, codigo_honorario, evidencia):
    if not codigo_padre:
        return "NO_SUBSANABLE_AUTOMATICO"

    if codigo_padre_es_componente(codigo_padre):
        return "NO_SUBSANABLE_AUTOMATICO"

    if fisico_contradice_bloque(evidencia):
        return "NO_SUBSANABLE_AUTOMATICO"

    if multiples_padres_compatibles(evidencia):
        return "AMBIGUO_ENTRE_BLOQUES"

    if se_puede_reconstruir_directo(evidencia):
        return "RECONSTRUCCION_DIRECTA"

    if se_puede_reconstruir_sintetico_seguro(evidencia):
        return "RECONSTRUCCION_SINTETICA_SEGURA"

    return "REQUIERE_REVISION"
```

## 2. Promoción de estado

```python
def resolver_estado_final(validacion_fuerte, auditoria_ia, fue_sintetico, evidencia_fuerte):
    if validacion_fuerte and auditoria_ia == "OK":
        if fue_sintetico and evidencia_fuerte:
            return "SUBSANADO_FIRME"
        if fue_sintetico:
            return "SUBSANADO_DEBIL"
        return "SUBSANADO_FIRME"

    if auditoria_ia == "OK":
        return "REQUIERE_REVISION"

    return "NO_SUBSANADO"
```

---

# Cambios mínimos que te darían mejora real inmediata

Si quieres mejorar rápido, yo haría esto primero:

## Prioridad 1
- bloquear padre vacío
- bloquear padre componente
- crear estado `NO_SUBSANABLE_AUTOMATICO`

## Prioridad 2
- promoción automática de revisiones ya validadas
- consumo único por bloque

## Prioridad 3
- promoción de sintéticos seguros a `SUBSANADO_FIRME`

## Prioridad 4
- detección explícita de contradicción del físico

---

# Resultado esperado si aplicas esto

## Qué debería pasar

1. varios `REQUIERE_REVISION` pasarán a `SUBSANADO_FIRME`
2. varios falsos intentos pasarán a `NO_SUBSANABLE_AUTOMATICO`
3. FERR1498 dejará de contaminar el sistema con reconstrucciones falsas
4. una parte grande de los `SUBSANADO_DEBIL` mejorará a `SUBSANADO_FIRME`

## Qué no debes esperar
No todos los 35 desaparecerán mágicamente.  
Pero sí deberías conseguir que:

- caigan los falsos positivos,
- caigan las reconstrucciones incorrectas,
- y quede mucho más claro cuáles casos son realmente automáticos y cuáles no.

---

# Conclusión final

## La decisión correcta no es “forzar a subsanar más”
La decisión correcta es:

- **subsanar fuerte donde sí hay evidencia**
- **promover automáticamente lo que ya quedó validado**
- **y abortar de forma honesta donde el físico contradice la reconstrucción**

## Frase guía

Tu sistema no debería preguntar:

> “¿cómo hago para reconstruir este bloque como sea?”

Debería preguntar:

> “¿hay evidencia suficiente para reconstruir este bloque de forma segura y fuerte; y si no, debo abstenerme?”

Esa diferencia es la que te va a bajar de verdad los 35 fallos útiles.


---

# Regla estructural adicional: los grupos deben quedar separados y cerrados

Esta regla hay que dejarla **explícita** porque afecta directamente la validez del bloque 2108.

## Problema observado

A veces el sistema deja varios padres en cero seguidos y luego empieza a poner honorarios después, por ejemplo:

```text
FECR277821  1057366  6      MULETAS EN ALUMINIO CONVENCIONAL TALLA M      2  40700   81400   81400
FECR277821  1057367  2  13472  OSTEOSINTESIS EN ROTULA                    0  0       0       0
FECR277821  1057369  2  13471  OSTEOSINTESIS EN FEMUR CUELLO INTERTRO     0  0       0       0
FECR277821  1057370  2  39011  13471 HONORARIOS CIRUJANO GRUPO 13         1  886700  886700  886700
FECR277821  1057371  2  13471  PROCEDIMIENTO 13471                        0  0       0       0
FECR277821  1057372  2  39011  13471 HONORARIOS CIRUJANO GRUPO 13         1  158600  158600  158600
FECR277821  1057366  7      FIBERWIRE 5 WNEEDLE                           5  407000  2035000 2035000
FECR277821  1057366  6      BRACE DE RODILLA POSOPERATORIO LARGO          1  334400  334400  334400
```

Eso está mal por dos motivos:

1. se rompe la lógica del bloque contiguo;
2. visual y estructuralmente parece que los honorarios pertenecen al bloque equivocado o a varios padres a la vez.

---

## Regla correcta

## Cada grupo debe quedar cerrado inmediatamente

Si una glosa 2108 afecta solo el cirujano de un código padre, el bloque correcto debe salir así:

```text
PADRE_SOAT_EN_CERO
HONORARIO_CIRUJANO
```

Y si tiene más componentes:

```text
PADRE_SOAT_EN_CERO
HONORARIO_CIRUJANO
ANESTESIA
AYUDANTIA
SALA
MATERIALES
```

## Nunca hacer esto

```text
PADRE_A_EN_CERO
PADRE_B_EN_CERO
HONORARIO_B
PADRE_B_EN_CERO
HONORARIO_B
```

Porque eso mezcla bloques y hace imposible validar de forma fuerte cuál honorario corresponde a cuál padre.

---

## Regla operativa obligatoria para el writer

### Regla E1 — Un bloque se escribe completo antes de pasar al siguiente

Cuando `surgical_writer.py` genere la salida, debe respetar esta estructura:

1. escribir el padre en cero del bloque actual;
2. escribir inmediatamente el honorario cirujano de ese mismo bloque;
3. escribir los demás componentes de ese mismo bloque;
4. solo después pasar al siguiente padre.

## Nunca se deben apilar padres de distintos bloques antes de sus hijos.

---

## Regla E2 — Prohibido dejar dos padres consecutivos si no se cerró el primero

Si el writer va a escribir un nuevo padre, debe comprobar antes que el bloque anterior ya quedó cerrado al menos con:

- padre en cero
- honorario cirujano

Si no se ha cerrado, no puede abrir un nuevo bloque.

---

## Regla E3 — Validación de contigüidad por bloque

Después de reconstruir, la validación estructural debe comprobar que para cada bloque exista este patrón contiguo:

```python
bloque = [
    padre_en_cero,
    honorario_cirujano,
    ...
]
```

Y debe fallar si encuentra algo como:

- padre A
- padre B
- honorario B

o
- padre A
- padre B
- honorario A

---

## Regla E4 — Un solo padre base por bloque

Dentro de un mismo bloque no deben aparecer dos líneas padre en cero del mismo grupo salvo que realmente sean dos bloques distintos y completos.

Si existen dos procedimientos diferentes glosados en la misma factura, deben quedar así:

```text
PADRE_1
HONORARIO_1
COMPONENTES_1

PADRE_2
HONORARIO_2
COMPONENTES_2
```

No así:

```text
PADRE_1
PADRE_2
HONORARIO_1
HONORARIO_2
```

---

## Qué debe hacer tu sistema con el caso FECR277821

En ese caso, si realmente había dos glosas quirúrgicas separadas, el sistema debió generar dos bloques independientes y cerrados.

Ejemplo correcto esperado:

```text
13472 PADRE EN CERO
39004/390xx HONORARIO CIRUJANO DE 13472
...componentes de 13472 si existen

13471 PADRE EN CERO
39011 HONORARIO CIRUJANO DE 13471
...componentes de 13471 si existen
```

Pero si solo la glosa aplicaba al cirujano de `13471`, entonces **no debió abrir el padre `13472` ahí** salvo que también existiera glosa/evidencia concreta para ese bloque.

---

## Regla de decisión para múltiples bloques en una misma factura

Antes de escribir, el sistema debe tener una lista de bloques ya resueltos, por ejemplo:

```python
bloques_resueltos = [
    {
        "padre": "13472",
        "honorario": "39004",
        "componentes": [...]
    },
    {
        "padre": "13471",
        "honorario": "39011",
        "componentes": [...]
    }
]
```

Y el writer debe iterarlos **uno por uno**, escribiendo cada bloque completo.

---

## Regla de promoción / rechazo

Si el bloque no quedó separado y contiguo, el caso no puede ser:

- `SUBSANADO_FIRME`

Y normalmente tampoco debería ser:

- `SUBSANADO_DEBIL`

Debe caer como mínimo en:

- `REQUIERE_REVISION`

porque la estructura sigue ambigua aunque los códigos estén presentes.

---

## Frase guía para esta regla

**Los grupos quirúrgicos no solo deben existir: deben quedar claramente separados, cerrados y contiguos.**

Eso significa:

- primero el padre en cero,
- luego su cirujano,
- luego sus componentes,
- y solo después el siguiente grupo.
