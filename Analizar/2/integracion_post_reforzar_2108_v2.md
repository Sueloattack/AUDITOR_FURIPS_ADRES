# Cómo usar el post-procesador 2108 v2

## Qué hace este script

`post_reforzar_2108_v2.py` va un paso más allá del post-procesador anterior.

Ahora usa 4 fuentes al mismo tiempo:

1. **Reporte Excel del pipeline**
2. **FURIPS2 corregido**
3. **FURIPS2 original antes de normalizar**
4. **FURIPS2 reacondicionado**
5. **ZIP de facturas PDF**

## Objetivo

Reducir más glosas 2108 no firmes sin tocar de entrada toda tu arquitectura principal.

---

# Idea principal

El problema de muchos `NO_SUBSANADO` es este:

- tu pipeline detectó bien el padre y el honorario;
- el físico respalda el mismo par;
- el FURIPS original sí tenía el procedimiento padre con valor;
- pero el `FURIPS2` corregido no terminó cerrando el bloque como:
  - padre en cero
  - honorario cirujano

Entonces este script hace dos cosas:

## 1. Promoción simple
Si el bloque exacto ya existe en el `FURIPS2` corregido y el físico lo respalda, promueve a `SUBSANADO_FIRME`.

## 2. Refuerzo agresivo
Si el bloque no existe, pero:
- el padre es válido,
- el original tiene el procedimiento padre con valor,
- el físico menciona el mismo par padre/honorario,
- y no hay reglas duras de bloqueo,

entonces inserta un **bloque mínimo**:

```text
PADRE_EN_CERO
HONORARIO_CIRUJANO
```

usando:
- la descripción del padre desde el original o el reacondicionado,
- y el valor del honorario tomado del valor del procedimiento padre original.

Después vuelve a validar y, si el bloque quedó exacto y físico+FURIPS coinciden, promueve el caso.

---

# Cuándo este script sí ayuda mucho

Sirve especialmente para casos como:

- `NO_SUBSANADO`
- con reglas tipo `CREAR_CIRUJANO_SINTETICO`
- `USAR_HONORARIO_NORMATIVO_BD`
- `BLOQUE_NO_CERRADO`

donde realmente faltaba cerrar el bloque, no reinterpretar todo el caso.

---

# Cuándo NO debe intervenir

No debe “rescatar” casos donde existan reglas duras como:

- `BLOQUEAR_PADRE_VACIO`
- `NO_RECONSTRUIR_SI_EL_FISICO_LO_NIEGA`

y tampoco debe forzar subsanación cuando el padre es:

- vacío
- un 39XXX
- o un componente (anestesia, ayudantía, sala, materiales)

---

# Modo conservador vs agresivo

## Modo conservador
Solo promueve lo que ya estaba bien estructurado en el `FURIPS2` corregido.

## Modo agresivo
Además:
- inserta bloques mínimos padre→cirujano
- resuelve ciertas ambigüedades simples cuando queda un único candidato fuerte
- y luego vuelve a promover

---

# Resultado real en tus archivos actuales

Probado con:

- `reporte_auditoria_test_gigante_aud.xlsx`
- `FURIPS2_corregido_test_gigante_aud.txt`
- `FURIPS2_31011.txt`
- `FURIPS2_reacondicionado_test_gigante_reac.txt`
- `FACTURAS.zip`

## Resultado observado en modo agresivo
- **No firmes antes:** 102
- **No firmes después:** 36
- **Reducción estimada lograda:** 66

## Qué significa
Sí, con esta lógica **sí veo posible bajar de 40** en tu caso actual.

Pero debes tomarlo como una estrategia **agresiva y controlada**, no como verdad absoluta para todos los paquetes.

---

# Cómo se integra con tus scripts

La idea correcta es usarlo como **post-procesador** después de tu pipeline.

## Flujo recomendado

1. corre tu pipeline normal
2. genera:
   - `FURIPS2_corregido_*.txt`
   - `reporte_auditoria_*.xlsx`
3. luego corre este script
4. y entregas como salida final:
   - reporte reforzado
   - FURIPS2 reforzado

---

# Comando de uso

```bash
python post_reforzar_2108_v2.py   --report reporte_auditoria_test_gigante_aud.xlsx   --furips2-corr FURIPS2_corregido_test_gigante_aud.txt   --furips2-orig FURIPS2_31011.txt   --furips2-reac FURIPS2_reacondicionado_test_gigante_reac.txt   --facturas-zip FACTURAS.zip   --out-report reporte_auditoria_test_gigante_aud_post2108_v2.xlsx   --out-csv cambios_post2108_v2.csv   --out-furips2 FURIPS2_corregido_test_gigante_aud_post2108_v2.txt   --mode agresivo
```

---

# Qué archivos genera

## 1. Reporte Excel reforzado
Agrega hojas nuevas:
- `Resultado Glosas Post2108_v2`
- `Cambios Post2108_v2`

## 2. CSV de cambios
Lista:
- promociones a `SUBSANADO_FIRME`
- e inyecciones de bloques mínimos

## 3. FURIPS2 parcheado
Entrega un nuevo `FURIPS2` ya reforzado con los bloques mínimos que faltaban.

---

# Qué cambios sí hace este script

## Sí hace
- promueve estados
- inserta bloque mínimo padre→cirujano
- resuelve algunas ambigüedades simples
- genera un nuevo FURIPS2 corregido

## No hace
- no intenta arreglar casos donde el físico contradice el magnético
- no reconstruye anestesia/ayudantía/sala/materiales complejos
- no toca las reglas duras de seguridad
- no reemplaza tu pipeline principal

---

# Cuándo yo lo usaría

Lo usaría ya mismo como capa adicional.

Porque hoy tu cuello de botella no es solo la extracción de IA.  
También es que:

- varios bloques sí son recuperables desde el original,
- pero tu pipeline los deja incompletos,
- y eso infla artificialmente los `NO_SUBSANADO`.

Este script ataca justo esa brecha.

---

# Recomendación práctica

## Usa este orden

### Fase 1
Usa el script en `--mode agresivo` para bajar el volumen de fallidos.

### Fase 2
Revisa los casos que sigan no firmes.
Ahí sí ataca:
- ambigüedad entre bloques
- contradicción del físico
- padres inválidos
- componentes no quirúrgicos usados como padre

### Fase 3
Lleva las reglas que funcionen de este post-procesador al pipeline principal.

---

# Advertencia importante

Este script está diseñado para **bajar brecha rápido y de forma útil**, no para reemplazar un rediseño completo del motor 2108.

La lógica fuerte sigue siendo esta:

- no rescatar casos con padre vacío,
- no rescatar casos donde el físico contradice,
- y no inventar bloques complejos completos si solo tienes evidencia parcial.

---

# Resumen final

## Sí, veo posible bajar de 40
Con esta versión v2, en tu caso actual, sí se ve posible bajar de 40.

## Por qué funciona mejor
Porque ya no depende solo del `FURIPS2` corregido actual.

También usa:
- el **original** para recuperar el valor y la descripción del procedimiento,
- el **reacondicionado** para apoyar la estructura,
- y el **físico** para no crear bloques sin soporte.

## Frase guía
Cuando el corregido no cerró el bloque, pero el original y el físico sí lo soportan, conviene reforzar el bloque en vez de dejar el caso como fallido.
