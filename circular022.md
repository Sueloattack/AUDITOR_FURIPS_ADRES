# Especificaciones de Validación FURIPS 1 y 2 - Circular 022 (ADRES)

Documento de reglas de negocio y estructuras para el validador automático de archivos planos FURIPS 1 y FURIPS 2 correspondientes a la Circular 022 de la ADRES.

---

## 1. Reglas Generales de Archivo

Aplica para todos los archivos `.txt` procesados por el sistema:

* **Extensión:** `.txt` (Plano estricto).
* **Delimitador:** Coma `,` (Prohibido el uso de comas dentro de descripciones de texto).
* **Campos vacíos:** Se representan sin espacios entre delimitadores (ej: `dato1,,dato3`).
* **Caracteres prohibidos:** 
  * Comillas `""`
  * Caracteres especiales de fin de archivo/registro
  * Separadores de miles o decimales en campos numéricos
  * Ceros a la izquierda (padding) para alinear textos
* **Formatos de Fecha:** `DD/MM/AAAA`
  * Regex: `^(0[1-9]|[12][0-9]|3[01])/(0[1-9]|1[0-2])/\d{4}$`
* **Formatos de Hora:** `HH:MM` (Formato 24 horas)
  * Regex: `^([01][0-9]|2[0-3]):[0-5][0-9]$`

---

## 2. Nombres de Archivo

El script debe verificar mediante expresiones regulares que los nombres de los archivos cumplan la nomenclatura oficial:

* **FURIPS 1:** `^FURIPS1\d{12}\d{8}\.txt$` 
  *(FURIPS1 + Cod. Habilitación[12] + DDMMAAAA[8])*
* **FURIPS 2:** `^FURIPS2\d{12}\d{8}\.txt$` 
  *(FURIPS2 + Cod. Habilitación[12] + DDMMAAAA[8])*

---

## 3. Reglas FURIPS 1 (Detalle de Reclamación)

**Validación Estructural:** Cada línea procesada mediante `split(',')` debe tener exactamente **102 columnas** (Índices `0` a `101`).

### A. Catálogos Estrictos

| Índice (F1) | Campo | Valores Permitidos |
| :---: | :--- | :--- |
| `1` | **RGO** | `0`, `1`, `6` o `Vacío` (si es nueva). |
| `9` | **Tipo Doc Víctima** | `CC`, `CE`, `CN`, `PA`, `RC`, `TI`, `AS`, `MS`, `CD`, `SC`, `DE`, `PE`, `PT` |
| `13` | **Sexo Víctima** | `F`, `M`, `O` |
| `18` | **Condición Víctima** | `1`, `2`, `3`, `4` (Obligatorio si Naturaleza = `01`) |
| `19` | **Naturaleza Evento** | `01`, `02`, `03`, `04`, `05`, `06`, `07`, `08`, `09`, `10`, `11`, `12`, `13`, `14`, `15`, `16`, `17`, `25`, `26`, `27` |
| `26` | **Zona Ocurrencia** | `U`, `R` (Vacío permitido) |
| `27` | **Estado Aseguramiento** | `1`, `2`, `3`, `4`, `6`, `7`, `8` |
| `30` | **Tipo Vehículo** | `1`, `2`, `3`, `4`, `5`, `6`, `7`, `8`, `10`, `14`, `17`, `19`, `20`, `21`, `22` |
| `36` | **Cobro Agotamiento** | `0`, `1` |
| `38` | **Complejidad Quirúrgica**| `1`, `2`, `3` |
| `41` | **Se prestó UCI** | `0`, `1` |
| `43` | **Tipo Doc Propietario** | `CC`, `CE`, `PA`, `RC`, `TI`, `AS`, `MS`, `CD`, `SC`, `DE`, `PE`, `PT`, `NI`, `TI` |
| `57` | **Tipo Doc Conductor** | `CC`, `CE`, `PA`, `RC`, `TI`, `AS`, `MS`, `CD`, `SC`, `DE`, `PE`, `PT` |
| `63` | **Tipo Referencia** | `1`, `2`, `3` |
| `93` | **Tipo Doc Médico** | `CC`, `CE`, `PE`, `PA`, `PT` |
| `100` | **Servicios Habilitados** | `0`, `1` |

### B. Validaciones Cruzadas (Condicionales)

1. **Vehículo Asegurado / Falsa / D2497 (`F1[27]` es `1`, `4` o `6`):**
   * Obligatorios: Placa (`F1[29]`), Cód. Aseguradora (`F1[31]`), Póliza (`F1[32]`), F. Inicio (`F1[33]`), F. Fin (`F1[34]`).
2. **Vehículo Fantasma (`F1[27]` es `3`):**
   * Vacíos Obligatorios: Datos del propietario (Índices `43` al `52`) y conductor (Índices `53` al `62`) DEBEN estar vacíos.
3. **Accidente de Tránsito (`F1[19]` es `01`):**
   * Obligatorios: Radicado SIRAS (`F1[35]`) y Condición Víctima (`F1[18]`).
4. **Validación UCI (`F1[41]` es `1`):**
   * Lógica: Días UCI (`F1[42]`) debe ser un entero `> 0`.

---

## 4. Reglas FURIPS 2 (Detalle de Factura)

**Validación Estructural:** Cada línea procesada debe tener exactamente **9 columnas** (Índices `0` a `8`).

| Índice (F2) | Campo | Regla de Validación |
| :---: | :--- | :--- |
| `0` | **Num Factura** | String (Max 20). Obligatorio. |
| `1` | **Consecutivo** | String (Max 20). **Debe ser IDÉNTICO a `F1[3]`**. |
| `2` | **Tipo Servicio** | Numérico: `1`, `2`, `3`, `4`, `5`, `6`, `7`, `8`. |
| `3` | **Cod. Servicio** | String (Max 15). Vacío si `F2[2] IN (3, 4, 5, 7, 8)`. |
| `4` | **Descripción** | String (Max 100). Sin comas. |
| `5` | **Cantidad** | Numérico `>= 0`. |
| `6` | **V. Unitario** | Numérico `>= 0`. Sin separadores de miles/decimales. |
| `7` | **V. Facturado** | Numérico `>= 0`. Fórmulas: `F2[5] * F2[6] == F2[7]`. |
| `8` | **V. Reclamado** | Numérico `>= 0`. Lógica: `F2[8] <= F2[7]`. |

### ⚠️ Excepción Crítica: Procedimientos Quirúrgicos Manual Tarifario
Si el `Tipo de Servicio (F2[2])` es `2` (Procedimiento) y pertenece al desglose de honorarios (Anexo Técnico 1):
* **Línea Principal (Código Principal):** 
  * Los campos de Cantidad (`F2[5]`), V. Unitario (`F2[6]`), V. Facturado (`F2[7]`) y V. Reclamado (`F2[8]`) **DEBEN SER ESTRICTAMENTE `0`**.
* **Líneas Hijas (Honorarios, Sala, Materiales):**
  * Llevan los valores reales `> 0`.

---

## 5. Auditoría Cruzada (Matemática F1 vs F2)

El script debe acumular los montos del FURIPS 2 para cotejarlos contra la declaración del FURIPS 1:

* **Validación Gastos Médicos (Tipos `1, 2, 4, 5, 6, 7, 8`):**
  * `F1[96]` (Total Fac Médicos) == `SUM(F2[7])` (Excluyendo `F2[2] == 3`)
  * `F1[97]` (Total Rec Médicos) == `SUM(F2[8])` (Excluyendo `F2[2] == 3`)

* **Validación Transporte Primario (Solo Tipo `3`):**
  * `F1[98]` (Total Fac Transporte) == `SUM(F2[7])` (Solo donde `F2[2] == 3`)
  * `F1[99]` (Total Rec Transporte) == `SUM(F2[8])` (Solo donde `F2[2] == 3`)

---

## 6. Flujo Recomendado para el Validador (Pseudocódigo)

1. Verificar que existen archivos con la convención de nombre correcta.
2. Leer FURIPS 1, validar `split(',').length == 102`.
3. Validar F1: Regex (fechas, horas, números), rangos de catálogos y lógica cruzada de vehículo.
4. Leer FURIPS 2, validar `split(',').length == 9` en cada línea.
5. Validar F2: Consecutivo coincide con F1, matemática interna (`Cant * VU == VT`) contemplando la excepción Quirúrgica (`0`).
6. Sumarizar F2 y cruzar contra campos `96`, `97`, `98` y `99` de FURIPS 1.
7. Retornar array de errores (Línea, Campo, Razón) o bandera de `Aprobado`.