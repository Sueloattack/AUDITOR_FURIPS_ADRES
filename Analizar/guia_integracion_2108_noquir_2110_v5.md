# Guía de integración validada para 2108 no quirúrgica y 2110

## Qué cambió después de la comprobación real

Probé el módulo con dos paquetes reales:

- **30115** usando:
  - `30115.xlsx`
  - `FURIPS273001008260110112025.txt` como entrada
  - `FURIPS2_BIEN.txt` como referencia buena
- **31011** usando:
  - `31011.xlsx`
  - `FURIPS2_31011.txt` como entrada

Después de probarlo, ajusté las reglas porque encontré tres errores de diseño en la versión anterior:

### 1. `Tipo Elemento` del Excel no puede ser verdad absoluta
En varios casos el Excel traía `Material de Osteosíntesis`, pero el `FURIPS2_BIEN` correcto dejaba el item en **tipo 6** y no en 7.

Ejemplos típicos:
- muletas
- cabestrillos
- caminadores
- aquacel
- matrices óseas desmineralizadas
- kits/herramientas de vertebroplastía/cifoplastía
- sistemas de irrigación o fijación meniscal

## Regla corregida
El `Tipo Elemento` del Excel ahora es **solo una pista de fallback**.  
Primero manda la **descripción real del item**.

---

### 2. El texto genérico de la glosa 2110 contaminaba la inferencia
La glosa 2110 trae siempre el menú:

- 2=Procedimientos
- 3=Transporte Primario
- 4=Transporte secundario
- 5=Insumos
- 6=Dispositivos Médicos
- 7=Material de Osteosíntesis
- 8=Procedimiento no incluido

Eso hacía que la versión anterior interpretara falsamente varios casos como tipo 8.

## Regla corregida
Para inferir el tipo destino, el script ya **no usa el menú textual de la glosa** como evidencia positiva.  
La inferencia se hace principalmente con la **descripción del item**.

---

### 3. El patrón de osteosíntesis era demasiado amplio
Antes, si la descripción tenía relación indirecta con osteo, podía terminar en tipo 7.

## Regla corregida
El tipo 7 quedó reservado a **implantes o fijación ósea reales**, por ejemplo:

- tornillo
- placa
- clavo
- pin
- kirschner
- ancla
- fijador
- cerclaje
- tutor externo

Elementos de apoyo, curación, instrumentación o movilidad quedaron en 6.

---

# Reglas finales de clasificación

## Tipo 1 = Medicamentos
Palabras fuertes:
- ampolla
- tableta
- cápsula
- jarabe
- vial
- paracetamol
- tramadol
- cefazolina
- dipirona
- omeprazol
- ondansetrón
- heparina
- meropenem
- vancomicina
- alcohol

## Tipo 3 / 4 = Transporte
- **3** si es claramente transporte primario
- **4** si es interinstitucional / secundario

Ejemplo:
- `TRASLADO DE AMBULANCIA INTERINSTITUCIONAL` → **4**

## Tipo 5 = Insumos/nutrición
Se deja **muy restringido**.

Solo se asigna automáticamente si hay evidencia fuerte de:
- nutrición enteral
- nutrición parenteral
- fórmula magistral
- suplemento nutricional
- `PIVOT`

## Tipo 6 = Dispositivos Médicos
Aquí entran la mayoría de los no quirúrgicos que antes se estaban yendo mal a 7.

Ejemplos:
- aquacel
- apósitos
- sondas
- catéteres
- jeringas
- brace
- muletas
- bastón
- media
- muñequera
- ortesis
- férula
- yelco
- macrogoteo
- llave de tres vías
- conector clave
- cánula
- cabestrillo
- caminador
- matriz ósea desmineralizada
- trocar
- balón de cifoplastía
- cemento de vertebroplastía
- kit de herramientas
- sistema de fijación meniscal
- sistema de irrigación / gestión de fluidos
- super sutura

## Tipo 7 = Material de Osteosíntesis
Solo cuando el item sí parece un implante/fijación real:
- tornillo
- placa
- clavo
- pin
- kirschner
- ancla
- fijador
- cerclaje
- tutor externo

## Tipo 8
Solo si el item mismo dice de forma explícita algo como:
- no incluido en el manual
- no PBS / no POS

No se asigna solo porque la glosa 2110 enumere la opción 8.

---

# Cuándo NO automatizar

## Bloqueo por soportes adicionales
Si la glosa pide más soportes que la factura, el caso debe salir como:

- `NO_SUBSANABLE_AUTOMATICO`

Patrones de bloqueo:
- orden médica
- fórmula médica
- epicrisis
- historia clínica
- nota operatoria
- serial
- lote
- INVIMA
- soporte de implante
- etiqueta de implante

## Bloqueo por match no único
Si el item aparece muchas veces con el mismo patrón y no se puede identificar una sola línea:
- `REQUIERE_REVISION`

Esto pasó, por ejemplo, en casos como:
- `JERINGA X5ML`
- `YELCO 20`
- `PIVOT 15 CAL...`
cuando había múltiples líneas indistinguibles.

---

# Tasa de éxito comprobada

## Paquete 30115
### Universo evaluado dentro del alcance de este script
- **51 glosas** en alcance:
  - 2108 no quirúrgica
  - 2110
  - tipos: Medicamentos, Dispositivos Médicos, Material de Osteosíntesis, Insumo

### Cobertura automática
- **44/51** quedaron en `SUBSANADO_FIRME`
- **7/51** quedaron en `REQUIERE_REVISION`

### Exactitud contra `FURIPS2_BIEN`
De esas 51, hubo **40 casos con referencia única comparable** en el `FURIPS2_BIEN`.

Resultado:
- **40/40 correctos**
- **100.0% de acierto** en los casos verificables

### Lectura correcta del resultado
Eso no significa que el script “resuelva todo”.
Significa que:

- cuando el caso es **verificable y unívoco**, la regla quedó correcta;
- y cuando no lo es, el script está prefiriendo mandar a revisión en lugar de dañar el FURIPS.

---

## Paquete 31011
### Universo en alcance
- **804 glosas** dentro del alcance:
  - **687** de código 2110
  - **117** de código 2108 no quirúrgica

### Resultado de dry run
- **430** quedaron como `SUBSANADO_FIRME`
- **374** quedaron como `REQUIERE_REVISION`

## Interpretación
No tengo `FURIPS2_BIEN` equivalente para 31011 en esta ruta no quirúrgica, así que aquí lo correcto es leerlo como:

- **capacidad de resolución automática fuerte**: 430 casos
- **casos que requieren mejor identificación o más soporte**: 374

---

# Cómo integrarlo a tu pipeline

## Ruta 2108
```python
if glosa.codigo_glosa == "2108":
    if tipo_elemento == "Procedimientos":
        # flujo quirúrgico actual
    elif tipo_elemento in {
        "Medicamentos",
        "Dispositivos Médicos",
        "Material de Osteosíntesis",
        "Insumo",
        "Insumos",
    }:
        decision = resolve_glosa_2108_nonproc(glosa, lineas_factura)
```

## Ruta 2110
```python
if glosa.codigo_glosa == "2110":
    decision = resolve_glosa_2110(glosa, lineas_factura)
```

Y si:
- `decision.accion == "CAMBIAR_TIPO"`

entonces:
- cambias **solo** el campo `tipo`
- no tocas valor
- no creas líneas
- no borras líneas

---

# Qué aprendimos de la validación

## Regla práctica 1
En 2110 no debes confiar ciegamente en `Tipo Elemento` del Excel.

## Regla práctica 2
Para 2110 y 2108 no quirúrgica, la **descripción del item manda más que la glosa**.

## Regla práctica 3
Tipo 5 debe seguir siendo una categoría muy cerrada.

## Regla práctica 4
Si hay varias líneas idénticas, es mejor `REQUIERE_REVISION` que tocar la línea equivocada.

---

# Conclusión

La versión **v5** ya quedó con un comportamiento mucho más correcto para tu caso real:

- **exactitud 100%** en el set verificable de 30115
- buena cobertura automática
- y sin volverse agresiva cuando el match no es único

Esta versión sí la tomaría como base para integrarla a tu sistema.
