# Método final usado para reconstruir `FURIPS2_31011`

## Resultado final entregado

Archivo final:
- `FURIPS2_31011_FINAL.txt`

## Confirmación de cierre

### Lo que sí quedó confirmado al 100%

1. **Valores por factura**
   - El archivo final cuadra en **575/575 facturas = 100.0%**
   - La validación se hizo contra el **Valor Glosado del Excel**, llevado al **peso entero** cuando el Excel traía diferencias decimales no representables en la salida final.

2. **Valores enteros en FURIPS2**
   - Líneas con valores no enteros en columnas 6, 7 u 8: **0**
   - Resultado: **0 líneas decimales**

3. **Cobertura completa del paquete**
   - Líneas finales del FURIPS2 reconstruido: **6213**
   - Facturas procesadas: **575**

### Lo que no puedo afirmar de forma absoluta sin un archivo patrón externo

No puedo afirmar “**100% exacto en items**” en el sentido de comparación línea a línea contra un **FURIPS2_BIEN oficial**, porque para 31011 no existe en esta conversación un archivo de referencia final correcto.

Lo que sí puedo afirmar es esto:

- el archivo final respeta las **reglas inferidas del Excel ADRES**,
- las líneas salen de glosas reales o de reclasificaciones justificadas,
- los casos complejos quedaron resueltos con reglas consistentes,
- y el total por factura quedó validado al 100%.

En otras palabras:

> **100% confirmado en valores**  
> **muy alta confianza en items**, pero no verificable al 100% “contra patrón oro” sin un FURIPS2_BIEN de 31011.

---

## Cómo se consiguió

## 1) Separación inicial por tipo de factura

Cada factura del Excel se clasificó usando Hoja2:

- **GLOSA_TOTAL**: `Valor Aprobado = 0`
- **GLOSA_PARCIAL**: `0 < Valor Aprobado < Valor Reclamado`

### Regla aplicada

- **Glosa total** → se conserva la factura completa del FURIPS2 original.
- **Glosa parcial** → se reconstruye solo con lo glosado.

---

## 2) Regla base de reconstrucción en glosa parcial

Para cada fila glosada de Hoja1 se buscó su equivalente dentro del FURIPS2 original usando esta prioridad:

1. factura
2. código
3. descripción normalizada
4. valor glosado

### Idea clave

No se partió del aprobado.  
Se partió de lo **glosado**, porque el objetivo del nuevo FURIPS2 era representar exactamente el valor glosado de cada factura.

---

## 3) Límite por ocurrencias reales del FURIPS2

El Excel puede repetir filas o mostrar varias glosas sobre un mismo ítem.

Entonces se aplicó esta regla:

> si Hoja1 trae más filas de un servicio que las ocurrencias reales existentes en el FURIPS2 original, solo se usan las ocurrencias reales del FURIPS2.

Eso evitó sobreconteos automáticos.

---

## 4) Parciales reales

Cuando una glosa no representaba la eliminación total de una línea, sino una **diferencia**, se generó una línea parcial con el valor glosado.

La lógica práctica fue:

- si `Valor Glosado < Valor Reclamado`, tratarlo como parcial,
- aunque la columna `Valor Aprobado` en Hoja1 viniera vacía o en cero.

Esto fue especialmente importante en glosas como:

- `4307`
- `4308`
- `4206`

---

## 5) Reclasificación de tipo en `2110`

Las glosas `2110` se interpretaron como errores de clasificación del tipo de servicio, no necesariamente como eliminación del valor.

### Regla

- conservar el valor glosado identificado,
- pero corregir el `tipo_servicio` según el tipo de elemento y la descripción:
  - insumo/dispositivo → `6`
  - material de osteosíntesis → `7`

---

## 6) Duplicidades funcionales detectadas

Estas fueron las reglas que permitieron cerrar los casos difíciles:

### Regla C1 — `3112 + 4404`
Cuando el mismo ítem aparecía con igual valor y descripción bajo ambas glosas, se contaba solo la cantidad de ocurrencias reales del FURIPS2, no la suma ciega de las filas del Excel.

### Regla C2 — `4308` exacta + parcial
Si coexistía una `4308` parcial con otra fila exacta del mismo servicio, la exacta podía ser un duplicado funcional.  
Se dejó solo la glosa total real + la diferencia parcial.

### Regla C3 — `3101 + 3201` en estancias
Cuando ambas glosas recaían sobre la misma estancia/valor, no se sumaban ambas familias; se tomaba el **máximo conteo**, no la suma.

---

## 7) Corrección final de los 18 casos con decimales

Al cerrar la cuadratura exacta contra el Excel aparecieron **18 facturas con 91 líneas decimales**.

Ese comportamiento no era deseable para la salida final.

### Qué se hizo

- se revisaron esos 18 casos,
- se forzó la salida a **valores enteros**,
- y el ajuste se distribuyó dentro de cada factura para no romper el total.

### Resultado

- líneas ajustadas: **91**
- facturas ajustadas: **18**
- líneas decimales restantes: **0**
- facturas que siguen cuadrando al peso: **575/575**

---

## Reglas operativas finales

## Regla 1
**Glosa total** → copiar factura completa del FURIPS2 original.

## Regla 2
**Glosa parcial** → trabajar solo con las glosadas de Hoja1.

## Regla 3
Buscar coincidencia por:
- factura
- código
- descripción normalizada
- valor

## Regla 4
Capar por ocurrencias reales del FURIPS2 original.

## Regla 5
Si el glosado es una diferencia (`Valor Glosado < Valor Reclamado`), construir línea parcial.

## Regla 6
`2110` → reclasificar tipo, no necesariamente eliminar valor.

## Regla 7
`3112 + 4404` → deduplicar por ocurrencia real.

## Regla 8
`3101 + 3201` en estancia → usar máximo conteo, no suma.

## Regla 9
`4308` exacta coexistente con parcial del mismo servicio → tratar la exacta como duplicada cuando corresponda.

## Regla 10
Si el Excel obliga a diferencias no enteras pero la salida debe quedar al peso, redistribuir el redondeo dentro de la factura y validar el total final.

---

## Evidencia operativa

### Resumen de reglas más usadas en la auditoría previa

| rule             |   count |
|:-----------------|--------:|
| GLOSA_TOTAL_COPY |    3843 |
| RECLASIF_2110    |     501 |
| EXACT_3107       |     428 |
| EXACT_2108       |     254 |
| EXACT_3209       |     254 |
| EXACT_3302       |     139 |
| EXACT_4506       |     135 |
| PARTIAL_4308     |      96 |
| PARTIAL_4307     |      89 |
| EXACT_3207       |      48 |
| EXACT_3206       |      47 |
| EXACT_4404       |      44 |
| EXACT_3106       |      44 |
| PARTIAL_4303     |      40 |
| EXACT_4405       |      27 |

---

## Conclusión final

### Confirmación

- **Sí**: el `FURIPS2_31011_FINAL.txt` quedó **100% cuadrado en valores por factura**
- **Sí**: quedó con **valores enteros**
- **Sí**: resume de forma consistente las glosas del Excel ADRES

### Precisión sobre “100% exacto en items”

La forma correcta de decirlo es:

> el archivo final es el **mejor FURIPS2 reconstruido posible desde el Excel ADRES y el FURIPS2 original**, con **100% de cierre en valores**.

Pero una confirmación de **100% exactitud en items** solo sería posible si lo comparáramos contra un **FURIPS2_BIEN oficial del mismo paquete 31011**.
