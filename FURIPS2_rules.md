## del Anexo Técnico 1 del Decreto 780/2016 modificado por el Decreto 2466 de 2022, se registrará como valor

## unitario cero (0) en la primera línea correspondiente al código SOAT del procedimiento facturado, y en cada

## una de las líneas relacionadas a cada componente del procedimiento quirúrgico (numerales 47, 48 y 54 del

## Anexo técnico 1 D.780/16) se diligenciará el valor unitario conforme lo registrado en la factura de venta. Ver

## ejemplo de diligenciamiento en el numeral 4.2 del presente acto administrativo.

- Valor total facturado: Corresponde al producto de la cantidad de servicios multiplicado por los valores unitarios

## establecidos

## Nota: Diligenciamiento del FURIPS procedimientos quirúrgicos - Manual Tarifario: Cuando los servicios

## médico quirúrgicos prestados correspondan procedimientos quirúrgicos relacionados en el numerales 2 al 19

## del Anexo Técnico 1 del Decreto 780/2016 modificado por el Decreto 2466 de 2022,, se registrará como valor

## facturado cero (0) en la primera línea correspondiente al código SOAT del procedimiento facturado, y en cada

## una de las líneas relacionadas a cada componente del procedimiento quirúrgico (numerales 47, 48 y 54 del

## Anexo técnico 1 D.780/16) se diligenciará el valor facturado conforme lo registrado en la factura de venta. Ver

## ejemplo de diligenciamiento en el numeral 4.2 del presente acto administrativo.

- Valor total reclamado: Corresponde al valor reclamado por el prestador, que en ningún caso puede ser

## superior al valor facturado.

## Nota: Diligenciamiento del FURIPS procedimientos quirúrgicos - Manual Tarifario: Cuando los servicios

## médico quirúrgicos prestados correspondan procedimientos quirúrgicos relacionados en el numerales 2 al 19

## del Anexo Técnico 1 del Decreto 780/2016 modificado por el Decreto 2466 de 2022,, se registrará como valor

## reclamado cero (0) en la primera línea correspondiente al código SOAT del procedimiento facturado, y en

## cada una de las líneas relacionadas a cada componente del procedimiento quirúrgico (numerales 47, 48 y 54

## del Anexo técnico 1 D.780/16) se diligenciará el valor reclamado conforme lo registrado en la factura de venta.

## 3.4. Tabla 2. Anexo técnico de definición de campos del FURIPS 2

## El Nombre del archivo debe tener la siguiente estructura: FURIPS2CODIGOHABILITACIONDDMMAAAA en

## donde:

## FURIPS2 = Obligatorio, indica que el archivo corresponde a FURIPS.

## CODIGOHABILITACION = Código de la IPS, de acuerdo con la codificación asignada de habilitación por la

## Dirección Departamental de Salud – DDS.

## DDMMAAAA = Fecha de generación Archivo.

```
No.
Columna Concepto^ Descripción^
Valores
permitidos Longitud^
```
1. Datos de la reclamación.
1
Número factura.
Campo obligatorio
Número que corresponde al sistema de numeración o
consecutiva de cada entidad según las disposiciones de la
DIAN.

(^)
20
2 Númerode la reclamación^ consecutivo CampoDebe concordar^ Obligatorio. con^ el campo 4 del archivo FURIPS1 Debe ser Numérico si 20
2. Factura.
3 Tipo de servicio Campo obligatorio. 1


No.
Columna Concepto^ Descripción^
Valores
permitidos Longitud^
Seleccionar el tipo de tecnología en salud a reclamar de
acuerdo con la siguiente definición:
1=Medicamentos
2=Procedimientos
3=Transporte Primario
4=Transporte secundario
5=Insumos
6=Dispositivos Médicos
7=Material de Osteosíntesis
8=Procedimiento no incluido en el manual tarifario

1, 2, 3, 4, 5, 6 ,7, (^8)
4
Código del servicio
Campo obligatorio.
Para el caso de los medicamentos, aplicar CUM del INVIMA
y del Ministerio de Salud y Protección Social, conformado por
el No. de expediente-consecutivo. Ejemplo:
230327 - 1
Para los dispositivos médicos se debe registrar el registro
sanitario Invima.
Para los medicamentos vitales no disponibles autorizados
para importación, registrar el código IUM otorgado por el
Invima
Para el caso de los servicios médicos quirúrgicos que incluya
honorarios, estancias, ayudas diagnósticas, derechos de sala
quirúrgica e insumos del grupo quirúrgico 1 al 13 aplicar los
códigos del anexo 1 del Decreto 780/16 modificado por el
Decreto 2466 de 2022.
Como insumos, únicamente se registrarán los
medicamentos que correspondan a fórmulas magistrales,
productos nutricionales, fitoterapeuticos, cosméticos.,
jeringas prellenadas
Para los tipos de servicio 3, 4, 5, 7 y 8 este campo es vacío.
Codificación CUM si tipo
de servicio es uno (1)
Anexo 1 del Decreto
780/16 modificado por el
Decreto 2644/2022 si tipo
de servicio es dos (2)
Campo vacío para tipo de
servicio tres (3), cuatro
(4), cinco (5), siete (7) y
ocho (8)

### 15

### 5

```
Descripción del
servicio o elemento
reclamado
Campo obligatorio: Se debe realizar la descripción del
elemento reclamado cuando el tipo de servicio es (3), cuatro
(4), cinco (5), seis (6), siete (7) y ocho (8).
También será obligatorio aplicar la descripción del anexo 1
de la presente circular, cuando se facturen procedimientos
quirúrgicos de los numerales 47, 48 y 54 del manual tarifario
(anexo técnico 1 del decreto 780 de 2016 modificado por el
Decreto 2466 de 2022).
Cuando se reclame material de osteosíntesis, se debe
registrar cómo mínimo bajo la siguiente estructura:
Descripción del elemento + Tipo de Material + medida +
marca + nombre proveedor
Ejemplo: Tornillo de bloqueo en titanio 5.0mm L36mm
Johnson y Johnson suministros MO
Cuando los
procedimientos
quirúrgicos prestados
correspondan a los
relacionados en el los
numerales 2 al 19 del
anexo técnico 1 del
Decreto 780/
modificado por el Decreto
2466 de 2022). se debe
registrar de acuerdo con
la tabla del anexo 1 de la
presente circular.
```
### 100


```
No.
Columna Concepto^ Descripción^
Valores
permitidos Longitud^
6
Cantidad de servicios
Campo obligatorio
Mayor a cero excepto
para la línea del código
principal de los
procedimientos
quirúrgicos.
```
### 15

### 7

```
Valor unitario
Campo obligatorio No utilizar ningún tipo de separador de
miles y no debe incluir decimales.
Mayor a cero
Cuando los
procedimientos
quirúrgicos prestados
correspondan a los
relacionados en el los
numerales 2 al 19 del
anexo 1 del Decreto
780/2016 se debe
registrar cero (0)
```
### 15

### 8

```
Valor total facturado
Campo obligatorio. No utilizar ningún tipo de separador de
miles y no debe incluir decimales
Corresponde al producto de la cantidad de servicios
multiplicado por los valores unitarios establecidos
Mayor a cero
Cuando los
procedimientos
quirúrgicos prestados
correspondan a los
relacionados en los
numerales 2 al 19 del
anexo 1 del Decreto
780/2016 se debe
registrar cero (0)
```
### 15

### 9

```
Valor total reclamado
Campo obligatorio.
No se utilizará ningún tipo de separador de miles y no debe
incluir decimales.
Mayor a cero
Cuando los
procedimientos
quirúrgicos prestados
correspondan a los
relacionados en los
numerales 2 al 19 del
anexo 1 del Decreto
780/2016 se debe
registrar cero (0)
```
### 15

## 3.5. Ejemplo de diligenciamiento del FURIPS 2 cuando se facturan procedimientos quirúrgicos

```
Número
de
Factura
```
Consecutivo (^) ServicioTipo^
Código
Descripción
Cantidad (^) UnitarioValor^ FacturadoValor^ reclamadoValor^
FE123 123 2 15102 Desbridamiento por lesión superficial, más del 5 área corporal 0 0 0 0
FE123 123 2 39003 15102 - HONORARIOS CIRUJANO-GRUPO- 05 1 218000 218000 218000
FE123 123 2 39103 15102 - HONORARIOS ANESTESIA-GRUPO- 05 1 142500 142500 142500
FE123 123 2 39207 15102 - DERECHOS DE SALA - GRUPO- 05 1 388900 388900 388900
FE123 123 2 39302 15102 - MATERIALES-GRUPO- 05 1 159000 159000 159000


