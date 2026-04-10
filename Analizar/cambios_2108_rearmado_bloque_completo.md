# Corrección conceptual de 2108 procedimientos: por qué tu observación es correcta

## Error de mi propuesta anterior

Tienes razón: mi enfoque anterior **no subsanó la glosa real 2108 de procedimientos**.

Lo que hice fue una **transformación mínima**:

- padre en cero
- cirujano valorizado

Eso puede servir como cierre estructural básico, pero **no resuelve la glosa 2108 completa** cuando el bloque físico exige más componentes, por ejemplo:

- anestesia
- ayudantía
- derechos de sala
- y sus descripciones correctas por grupo

Tu ejemplo de `FECR338322` lo demuestra.

## Lo que yo dejé
```text
13270 padre en 0
39009 cirujano
```

## Lo que debió quedar
```text
13270 padre en 0
39009 cirujano grupo 11
39109 anestesiólogo
39122 ayudante
```

Entonces tu crítica es correcta:

> **eso no es subsanar la glosa; eso es solo inyectar parcialmente padre + cirujano.**

---

# Qué debe hacer realmente tu auditoría 2108 de procedimientos

## Principio base

El reacondicionamiento ya te deja bien el **item valorizado**.

Entonces la auditoría 2108 **no debe reconstruir la factura desde cero**, pero tampoco puede limitarse a padre + cirujano.

La ruta correcta es esta:

1. tomar el **reacondicionado** como base económica;
2. leer del físico / Excel / IA:
   - padre correcto
   - honorario cirujano correcto
3. consultar MySQL para:
   - grupo quirúrgico
   - porcentaje de liquidación
   - renombres / códigos de componentes
   - tarifas por componente
4. **rearmar el bloque completo**:
   - padre en cero
   - cirujano
   - anestesia
   - ayudantía
   - sala si aplica
5. dejar intacto el resto de la factura.

---

# Qué no debe hacer

## No debe seguir usando la lógica agresiva actual como camino por defecto
Porque esa lógica:
- reemplaza líneas,
- reorganiza más de lo necesario,
- y termina desacomodando lo que ya dejó bien el reacondicionador.

## Tampoco debe quedarse en la lógica mínima
Porque esa lógica:
- padre + cirujano
- no alcanza cuando el físico muestra un bloque con más componentes.

---

# Modelo correcto: rearmado completo desde reacondicionado

## Regla 1
**La base económica es el reacondicionado.**

## Regla 2
**La forma del bloque la define la combinación:**
- físico
- Excel
- MySQL (grupo, porcentaje, renombres, tarifas)

## Regla 3
**El bloque 2108 de procedimientos se considera firmemente subsanado solo si queda completo.**

Eso significa:
- padre SOAT en cero
- cirujano correcto
- anestesia si corresponde al grupo/porcentaje
- ayudantía si corresponde al grupo/porcentaje
- sala si corresponde al grupo/porcentaje

## Regla 4
Si no puedes completar el bloque con consistencia:
- no es `SUBSANADO_FIRME`
- debe quedar en `REQUIERE_REVISION`

---

# Qué debe cambiar en tu flujo

## Antes
### Ruta actual equivocada para tu necesidad
- reacondicionamiento
- auditoría 2108 destruye/reordena
- postauditoría intenta rescatar

## Después
### Ruta correcta
- reacondicionamiento
- detección de glosa 2108 procedimiento
- selección del padre y cirujano correctos con físico/Excel
- consulta MySQL:
  - grupo quirúrgico
  - porcentaje
  - tarifas de especialista / anestesia / ayudantía / sala
- rearmado del **bloque completo**
- validación final del bloque

---

# Qué valida el bloque correcto

Un `SUBSANADO_FIRME` real de 2108 procedimientos debe cumplir:

1. padre SOAT en cero
2. cirujano correcto
3. descripción del cirujano con grupo correcto
4. anestesia si la tarifa del grupo la exige
5. ayudantía si la tarifa del grupo la exige
6. sala si la tarifa del grupo la exige
7. bloque contiguo
8. sin duplicidades ilógicas
9. sin destruir la base económica del reacondicionado

---

# Tu ejemplo FECR338322

## Físico esperado
- `13270` padre
- `39009` cirujano
- `39109` anestesiólogo
- `39122` ayudante

## Lo que eso implica
No basta con decir:
- “padre presente”
- “cirujano presente”

Hay que decir:
- “bloque del procedimiento 13270 rearmado completo para grupo 11”

Eso cambia totalmente la definición de éxito.

---

# Qué hace el .py adjunto

El archivo `glosa_2108_procedimientos_rearmar_bloque.py` propone exactamente esta ruta:

- toma decisiones 2108 ya resueltas a nivel padre/cirujano/grupo/porcentaje
- busca base valorizada en el reacondicionado
- calcula componentes por tarifa SQL
- arma un bloque FURIPS2 completo:
  - padre
  - cirujano
  - anestesia
  - ayudantía
  - sala

## Importante
Es una **ruta conceptual corregida** y lista para integrar.
No pretende correr sola sin las funciones de tu proyecto:
- `obtener_datos_honorario`
- `obtener_tarifa`
- `buscar_renombre`
- `detectar_porcentaje`
- `obtener_codigos_grupo`

---

# Qué te recomiendo hacer ahora

## No uses como criterio de éxito:
- “padre + cirujano = suficiente”

## Usa como criterio de éxito:
- “bloque completo exigido por grupo y porcentaje”

## En tu pipeline
Haz que 2108 procedimientos tenga dos etapas:

### Etapa A — identificar padre/honorario correcto
- físico
- Excel
- IA
- MySQL

### Etapa B — rearmar bloque completo
- desde el reacondicionado
- con grupo y porcentaje reales
- sin rehacer toda la factura

---

# Conclusión

Tu observación es correcta y mi propuesta anterior quedó corta.

## Lo correcto no es:
- mínima inyección padre + cirujano

## Lo correcto es:
- **rearmado completo del bloque quirúrgico desde lo que dejó el reacondicionamiento**, usando:
  - grupo
  - porcentaje
  - renombres
  - tarifas SQL

Ese es el único camino para que un `SUBSANADO_FIRME` de 2108 procedimientos sea realmente firme.
