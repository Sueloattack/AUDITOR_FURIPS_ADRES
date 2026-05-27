# Ruta nueva para glosas 2103: corrección de fecha de ingreso/egreso de FURIPS1

## Qué resuelve este módulo

Este módulo está diseñado **solo** para glosas **2103** donde el problema sí es corregible
con la información de la glosa y la factura, específicamente cuando la inconsistencia es sobre:

- `fecha_ingreso`
- `fecha_egreso`

del **FURIPS1**.

## Qué NO intenta resolver

No intenta resolver glosas 2103 de:

- fecha del evento
- póliza
- tipo de evento
- condición del accidentado
- documento físico
- campos administrativos distintos a ingreso/egreso

Esas se dejan **fuera de alcance**.

---

# Idea central

Tu sistema no debe tratar todas las 2103 igual.

La ruta correcta es:

1. filtrar solo las 2103 que hablen de `ingreso` o `egreso`
2. extraer una fecha soporte explícita desde la anotación
3. si la extracción es clara, proponer la corrección de `fecha_ingreso` o `fecha_egreso`
4. si no es clara, mandar a revisión

## Regla clave
**No corregir automáticamente si la anotación no trae una fecha soporte explícita.**

---

# Criterio de automatización

## Se corrige automáticamente cuando:

### Caso A — ingreso con soporte explícito
Ejemplo:
- `FECHA DE INGRESO FISICO 17/06/2024 VS MAGNETICO 29/06/2024`

Resultado:
- `fecha_ingreso = 2024-06-17`

### Caso B — egreso con soporte explícito
Ejemplo:
- `FECHA EGRESO FORMULARIO 01 01 2025 VS FECHA EGRESO HC 13 01 2025`

Resultado:
- `fecha_egreso = 2025-01-13`

### Caso C — soporte único explícito para el campo
Ejemplo:
- `FECHA INGRESO). SE EVIDENCIA EN FOLIO 7 22/04/2025`

Resultado:
- `fecha_ingreso = 2025-04-22`

---

# Cuándo NO corregir automáticamente

## 1. Cuando la glosa menciona ingreso y egreso al mismo tiempo
Ejemplo:
- `FECHA DE INGRESO Y EGRESO ...`

Si no viene clarísimo qué fecha corresponde a cuál campo, el caso queda en:

```text
REQUIERE_REVISION
```

## 2. Cuando menciona el campo pero no trae fecha explícita
Ejemplo:
- `CERTIFICADO DE ATENCION FECHA DE INGRESO VS FOLIO 30`

Aquí no hay una fecha concreta para aplicar.

Resultado:
```text
REQUIERE_REVISION
```

## 3. Cuando la 2103 es de otro tema
Ejemplos:
- fecha del evento
- póliza
- tipo de evento
- condición del accidentado

Resultado:
```text
IGNORAR_FUERA_DE_ALCANCE
```

---

# Qué hace el script

## Entrada
- Excel de glosas (`Hoja1`)

## Salida
1. CSV completo con todas las decisiones
2. CSV deduplicado por:
   - factura
   - campo objetivo
   - fecha nueva

## Opcional
Si le pasas un CSV de FURIPS1 ya parseado con columnas:

- `factura`
- `fecha_ingreso`
- `fecha_egreso`

también te genera un CSV corregido.

---

# Formato esperado del CSV FURIPS1 opcional

```csv
factura,fecha_ingreso,fecha_egreso
FECR331035,2025-01-01,2025-01-01
FECR332690,2024-12-20,2024-12-28
```

El script actualizará solo:
- `fecha_ingreso`
- o `fecha_egreso`

según la decisión segura detectada.

---

# Cómo integrarlo con tu sistema

## Ruta sugerida en pipeline

```python
if glosa.codigo_glosa == "2103":
    if habla_de_ingreso_o_egreso(glosa.descripcion_anotacion):
        decision = resolver_2103_fechas(glosa)
    else:
        ignorar_o_enrutar_a_otra_logica()
```

## Resultado esperado
- si la decisión es segura, actualizas el campo correcto del FURIPS1
- si no, dejas la glosa en revisión

---

# Política correcta para 2103

## Sí automatizar
- solo `fecha_ingreso`
- solo `fecha_egreso`
- con fecha soporte explícita

## No automatizar
- ingreso + egreso simultáneo ambiguo
- anotación sin fecha
- fecha del evento
- póliza
- tipo de evento
- cualquier inconsistencia no relacionada con ingreso/egreso

---

# Comando de uso

## Solo auditoría
```bash
python resolver_glosa_2103_fechas_furips1.py   --excel 31011.xlsx   --out-csv decisiones_2103_31011.csv   --out-dedup-csv correcciones_2103_31011.csv
```

## Auditoría + aplicación a CSV FURIPS1
```bash
python resolver_glosa_2103_fechas_furips1.py   --excel 31011.xlsx   --out-csv decisiones_2103_31011.csv   --out-dedup-csv correcciones_2103_31011.csv   --furips1-csv-in furips1_parseado.csv   --furips1-csv-out furips1_parseado_corregido.csv
```

---

# Resultado de las pruebas con tus excels

## 30115.xlsx
- glosas 2103 totales: 6
- objetivo ingreso/egreso: 2
- auto-corregibles seguras: 2
- cobertura sobre objetivo: **100%**

## 31011.xlsx
- glosas 2103 totales: 56
- objetivo ingreso/egreso: 31
- auto-corregibles seguras: 20
- requieren revisión: 11
- cobertura sobre objetivo: **64.5%**

## Lectura correcta de ese resultado
No significa que falle en las otras 11.
Significa que en esas 11 el texto no da suficiente precisión para corregir automáticamente
sin inventar.

Y eso es exactamente lo correcto para una ruta conservadora.

---

# Ejemplos de corrección segura detectada

## Ingreso
- `FECR280550` → `fecha_ingreso = 2024-06-17`
- `FECR282037` → `fecha_ingreso = 2024-07-03`
- `FECR343060` → `fecha_ingreso = 2025-05-22`
- `FERR1179` → `fecha_ingreso = 2024-08-12`

## Egreso
- `FECR331035` → `fecha_egreso = 2025-01-13`
- `FECR332690` → `fecha_egreso = 2024-12-27`
- `FECR334459` → `fecha_egreso = 2025-07-16`
- `FECR341640` → `fecha_egreso = 2025-08-18`
- `FERR1483` → `fecha_egreso = 2025-08-23`

---

# Resumen final

Este módulo no intenta “ganarse” todas las 2103.
Solo resuelve las que sí se pueden corregir con seguridad.

## Regla guía
**En 2103, corrige automáticamente solo cuando la anotación te diga claramente qué campo cambiar y cuál es la fecha correcta.**

Todo lo demás:
- revisión
- o fuera de alcance
