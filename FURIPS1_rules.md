## 3.2. Tabla 1. Anexo técnico de definición de campos del FURIPS 1.

## El Nombre del archivo debe tener la siguiente estructura: FURIPS1CODIGOHABILITACIONDDMMAAAA en

## dónde:

## FURIPS1: Obligatorio, indica que el archivo corresponde a FURIPS1.


## CODIGOHABILITACION: Obligatorio, código de la IPS, de acuerdo con la codificación asignada de habilitación

## por la Dirección Departamental de Salud – DDS, este dato debe coincidir con el diligenciado en el campo 5

## “Código de habilitación del prestador de servicios de salud.” del presente anexo.

## DDMMAAAA: Indica la fecha de generación del archivo.

No.
Columna
Concepto
Descripción
Valores permitidos
Longitud
I. Datos de la reclamación.
1 Número de radicado
anterior
Campo obligatorio en caso de diligenciarse RGO (Respuesta a
glosa u objeción)
Debe registrarse el número de radicado asignado a la primera
entrada de la reclamación.

#### 10

#### 2 RGO

```
Respuesta a Glosa u
objeción
Diligenciar en los siguientes casos:
0 = Glosa u objeción total
1 = Pago parcial
6 = Glosa Transversal
Si la reclamación es nueva, el campo debe ser vacío.
```
#### 0,1, 6

```
Vacío para
reclamaciones nuevas
```
#### 1

3 Número de factura. Campo obligatorio.
Número que corresponde al sistema de numeración o consecutivo
de cada entidad según las disposiciones de la DIAN.
Alfanumérico 20
4 Número consecutivo de
la reclamación
Campo Obligatorio. Corresponde al número asignado por el
prestador
Numérico 12
II. Datos del prestador de servicios de salud.
5 Código de habilitación
del prestador de
servicios de salud.
Campo obligatorio.
El código de habilitación asignado por la Dirección Departamental
de Salud incluye el número de la sede donde fue prestado el
servicio de salud.
Numérico 12
III. Datos de la víctima del evento catastrófico o accidente de tránsito.
6 Primer apellido de la
víctima
Campo obligatorio.
Registrar como aparece en el documento de identidad. En el caso
de no identificarse usar NN.

#### 20

7 Segundo apellido de la
víctima
Registrar como aparece en el documento de identidad. 30
8 Primer nombre de la
víctima
Campo obligatorio.
Registrar como aparece en el documento de identidad, en el caso
de no identificarse usar NN

#### 20

9 Segundo nombre de la
víctima
Registrar como aparece en el documento de identidad. 30
10 Tipo de documento de
identidad de la víctima
Campo obligatorio.
CC = Cédula de ciudadanía.
CE = Cédula de extranjería.
CN = Certificado de Nacido Vivo
PA = Pasaporte.
TI = Tarjeta de identidad.
RC = Registro civil.
AS = Adulto sin identificar.
MS = Menor sin identificar.
CD = Carnet Diplomático.
SC = Salvoconducto

#### CC, CE, CN, PA, TI,

#### RC, AS, MS, CD, SC,

#### PE, PT, DE,

#### 2


Columna
Concepto
Descripción
Valores permitidos
Longitud
PE = Permiso Especial de Permanencia
PT = Permiso por Protección Temporal
DE = Documento extranjero
11 Número de documento
de identidad de la
víctima
Campo obligatorio.
Corresponde al número de identificación de la víctima.
Para las víctimas con identificación MS o AS debe aplicarse las
especificaciones de la resolución 762 de 2023 de la ADRES, o
aquella que la modifique o sustituya.
Para las víctimas extranjeras que no presenten ningún tipo de
identificación se deberán identificar como MS o AS y se debe
aplicarse las especificaciones de la circular externa 29 de 2017 y/o
Circular 24 de 2019.

#### 16

```
12 Fecha de nacimiento de
la víctima
Corresponde a la fecha de nacimiento de la víctima. Formato
DD/MM/AAAA
```
#### 10

```
13 Fecha de fallecimiento Campo obligatorio si el paciente fallece en la atención Formato
DD/MM/AAAA
```
#### 10

```
14 Sexo de la víctima Campo obligatorio.
F = Femenino
M = Masculino
0 = Otro
```
#### F, M, O 1

```
15 Dirección de residencia
de la víctima
Campo obligatorio.
Si la victima fallece durante la atención se diligenciará la
información del familiar acompañante acudiente
```
#### 100

```
16 Código del
departamento de
residencia de la víctima
Campo obligatorio. Codificación DANE 2
17 Código del municipio de
residencia de la víctima
Campo obligatorio. Codificación DANE 3
18 Teléfono de la víctima Campo obligatorio.
Si la victima fallece durante la atención se diligenciará la
información del familiar acompañante acudiente.
```
#### 10

```
19 Condición de la víctima Campo obligatorio para el tipo de evento 01 Accidentes de
tránsito:
1 = Conductor
2 = Peatón
3 = Ocupante
4 = Ciclista
```
#### 1, 2, 3, 4 1

```
IV. Datos del sitio donde ocurrió el evento catastrófico o el accidente de tránsito.
20 Naturaleza del evento Campo obligatorio.
Indica la naturaleza que genera el evento.
01=Accidente de tránsito
02=Sismo
03=Maremoto
04=Erupción volcánica
05=Deslizamiento de tierra
06=Inundación
07=Avalancha
```
#### 01, 02, 03, 04, 05, 06,

#### 07, 08, 09, 10, 11, 12,

#### 13, 14, 15, 16, 17, 25,

#### 26, 27.

#### 2


Columna
Concepto
Descripción
Valores permitidos
Longitud
08=Incendio natural
09=Explosión terrorista
10=Incendio terrorista
11=Combate
12=Ataques a Municipios
13=Masacre
14=Desplazados
15= Mina antipersonal
16=Huracán
17= Otro
25=Rayo
26=Vendaval
27=Tornado
21 Descripción del otro
evento
Campo obligatorio si la naturaleza del evento es otro (17). se acepta vacío 25
22 Dirección de ocurrencia
del evento
Campo obligatorio. 100
23 Fecha de ocurrencia del
evento
Campo obligatorio. Formato
DD/MM/AAAA

#### 10

```
24 Hora de ocurrencia del
evento
Campo obligatorio. Formato
HH:MM
(24 horas)
```
#### 5

```
25 Código del
departamento de
ocurrencia del evento
Campo obligatorio. Codificación DANE 2
26 Código del municipio de
ocurrencia del evento
Campo obligatorio. Codificación DANE 3
27 Zona de ocurrencia del
evento
Campo no obligatorio. U, R 1
V. Datos del Vehículo Involucrado en el Accidente de Tránsito.
28 Estado de
aseguramiento
Campo obligatorio.
1 = Asegurado
2 = No asegurado
3 = Vehículo fantasma
4 = Póliza falsa
6= Asegurado D.
7 = No Asegurado – Propietario indeterminado o sin información
8 = No Asegurado – Sin Placa
1, 2, 3, 4, 6, 7 y 8 1
29 Marca Campo obligatorio excepto cuando su estado de aseguramiento es
3
```
#### 15

```
30 Placa Campo obligatorio, si el estado de aseguramiento es 1, 2, 4, 6 o 7. 10
31 Tipo de Vehículo Campo obligatorio excepto cuando su estado de aseguramiento es
3.
1 = Automóvil
2 = Bus
3 = Buseta
4 = Camión
5 = Camioneta
6 = Campero
7 = Microbús
8 = Tractocamión
10 = Motocicleta
```
#### 1, 2, 3, 4, 5, 6, 7, 8,10,

#### 14, 17, 19, 20, 21, 22

#### 1


Columna
Concepto
Descripción
Valores permitidos
Longitud
14 = Motocarro
17 = Mototriciclo
19 = Cuatrimoto
20 = Moto Extrajera
21 = Vehículo Extranjero
22 = Volqueta
32 Código de la
aseguradora
Campo obligatorio si el estado de aseguramiento es 1, 4 o 6. 6
33 Número de póliza SOAT Campo obligatorio si el estado de aseguramiento es 1, 4 o 6.
Como se registra en la póliza SOAT

#### 20

```
34 Fecha de inicio de
vigencia de la póliza
Campo obligatorio si el estado de aseguramiento es 1, 4 o 6. Formato
DD/MM/AAAA
```
#### 10

```
35 Fecha final de vigencia
de la póliza
Campo obligatorio si el estado de aseguramiento es 1, 4 o 6. Formato
DD/MM/AAAA
```
#### 10

```
36 Número de radicado
SIRAS (id_atencion)
Campo obligatorio. Cuando la naturaleza del evento sea
«01=Accidente de tránsito», se deberá registrar el número
id_atencion, generado por el sistema SIRAS cuando la IPS reporta
la atención.
Para las reclamaciones presentadas bajo el mecanismo de
respuesta a glosa cuya primera radicación fue anterior al
01/06/2023 este campo deberá diligenciarse con el nro. “0”
Alfanumérico 20
37 Cobro por agotamiento
tope Aseguradora
Campo obligatorio.
Se debe especificar si la reclamación corresponde a un cobro de
excedentes de gastos médicos una vez superado los topes de
cobertura reconocidos por las aseguradoras. cuando el vehículo
involucrado contaba con póliza SOAT adquirida a tarifa diferencial
en virtud del Decreto 2497 del 2022. Estado de aseguramiento 6
0 = No
1 = Si
```
#### 0, 1 1

```
VI. Datos Relacionados con la Atención de La Víctima
38 Código CUPS de
servicio principal de
hospitalización
Cuando se reclame estancia, se debe registrar el código CUPS del
servicio principal que originó la hospitalización de la víctima.
```
#### 6

(^39)
Complejidad del
procedimiento quirúrgico
Campo obligatorio cuando se facturen procedimientos quirúrgicos.
Se debe registrar de acuerdo con el nivel de complejidad del
procedimiento de grupo quirúrgico más alto.
1 = Alta
2= Media
3 = Baja

#### 1, 2, 3 1

```
40 Código CUPS del
procedimiento quirúrgico
principal
Obligatorio cuando se facturen procedimientos. Se debe registrar
el código CUPS del procedimiento quirúrgico principal
```
#### 6

```
41 Código CUPS del
procedimiento quirúrgico
secundario
Obligatorio cuando se facturen procedimientos. Se debe registrar
el código CUPS del procedimiento quirúrgico segundario
```
#### 6

(^42)
Se presto servicio UCI
Obligatorio cuando se facture estancia en UCI. Registre según el
caso:
0 = No
1 = Si

#### 0, 1 1


Columna
Concepto
Descripción
Valores permitidos
Longitud
43
Días de UCI reclamados
Campo Obligatorio cuando se facture estancia en UCI, se debe
registrar el número de días entre la fecha de ingreso y egreso de la
UCI

#### 2

VII. Datos del propietario del vehículo.
44 Tipo de documento de
identidad del propietario
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6 o 7.
CC = Cédula de ciudadanía.
CE = Cédula de extranjería.
CD = Carné Diplomático
DE= Documento Extranjero
SC= Salvoconducto
PE= Permiso Especial de Permanencia
PT= Permiso por Protección Temporal
NI = Número de identificación tributaria
TI = Tarjeta de Propiedad
El tipo de documento DE únicamente se permite cuando el
vehículo involucrado contenga placas extranjeras.

#### CC, CE, CD, DE, SC,

#### PE, PT, NI, TI

#### 2

45 Número de documento
de identidad del
propietario
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6 o 7.
Registrar como aparece en la tarjeta de propiedad

#### 16

46 Primer apellido del
propietario o razón
social en caso de
empresa.
Campo obligatorio. Si el estado de aseguramiento es 1, 2, 4, 6 o 7.
Registrar como aparece en la tarjeta de propiedad

#### 40

47 Segundo apellido del
propietario
Registrar como aparece en la tarjeta de propiedad 30
48 Primer nombre del
propietario
Campo obligatorio. Para el caso de persona natural, si el estado de
aseguramiento es 1, 2, 4, 6 o 7. Registrar como aparece en la
tarjeta de propiedad

#### 20

49 Segundo nombre del
propietario
Registrar como aparece en la tarjeta de propiedad 30
50 Dirección de residencia
del propietario
Campo obligatorio, si el estado de aseguramiento es 1, 2, 4, 6 o 7. 200
51 Teléfono de residencia
del propietario
Campo no obligatorio 10
52 Código del
departamento de
residencia del
propietario
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6 o 7. Codificación DANE 2
53 Código del municipio de
residencia del
propietario
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6 o 7. Codificación DANE 3
VIII. Datos del conductor involucrado en el accidente de tránsito.
54 Primer apellido del
conductor
Campo obligatorio. Si el estado de aseguramiento es 1, 2, 4, 6, o

8. Registrar como aparece en el documento de identidad o en la
licencia de conducción

#### 20

55 Segundo apellido del
conductor
Registrar como aparece en el documento de identidad o en la
licencia de conducción

#### 30

56 Primer nombre del
conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8.
Registrar como aparece en el documento de identidad o en la
licencia de conducción

#### 20


Columna
Concepto
Descripción
Valores permitidos
Longitud
57 Segundo nombre del
conductor
Registrar como aparece en el documento de identidad o en la
licencia de conducción

#### 30

58 Tipo de documento de
identidad del conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8.
CC = Cédula de ciudadanía.
CE = Cédula de extranjería.
PA = Pasaporte.
RC = Registro Civil
TI = Tarjeta de identidad.
AS = Adulto sin identificar
MS = Menor sin identificar
CD= Carné Diplomático
SC= Salvo Conducto
DE= Documento Extranjero
PE= Permiso Especial de Permanencia
PT= Permiso por Protección Temporal
Para el conductor con identificación MS o AS debe aplicarse las
especificaciones de la resolución 762 de 2023 de la ADRES, o
aquella que la modifique o sustituya.
Para el conductor extranjero que no presenten ningún tipo de
identificación se deberán identificar como MS o AS y se debe
aplicarse las especificaciones de la circular externa 29 de 2017
y/o Circular 24 de 2019.

#### CC, CE, PA, RC, TI,

#### MS, AS, CD, SC, DE,

#### PE, PT

#### 2

59 Número de documento
de identidad del
conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8.
Registrar como aparece en el documento de identidad o en la
licencia de conducción.
Para los conductores extranjeros con identificación, se debe usar
tipo de documento DE, y aplicarse las especificaciones de la
circular externa 29 de 2017

#### 16

60 Dirección de residencia
del conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8. 200
61 Código del
departamento de
residencia del conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8. Codificación DANE 2
62 Código del municipio de
residencia del conductor
Campo obligatorio si el estado de aseguramiento es 1, 2, 4, 6, o 8. Codificación DANE 3
63 Teléfono de residencia
del conductor
Campo no obligatorio 10
IX. Datos de remisión (La información se convierte en obligatoria siempre y cuando exista remisión de la víctima).

64 Tipo de referencia (^) Campo obligatorio cuando la víctima es trasladada de un centro
asistencial a otro.
1 = Remite paciente
2 = Orden de servicio
3 = Recibe paciente

#### 1, 2, 3 1

65 Fecha de remisión Campo obligatorio cuando exista remisión de la víctima. Formato
DD/MM/AAAA

#### 10

66 Hora de salida Campo obligatorio cuando exista remisión de la víctima. Formato HH:MM
(24 Horas)

#### 5

67 Código de habilitación
del prestador de
Campo obligatorio cuando exista remisión de la víctima. Registre el
código de habilitación de la IPS que remite.

#### 12


Columna
Concepto
Descripción
Valores permitidos
Longitud
servicios de salud
remitente.
68 Profesional que remite Campo obligatorio cuando exista remisión de la víctima. Registre el
primer nombre y apellido del profesional de salud que realiza la
remisión.

#### 60

```
69 Cargo de la persona que
remite
Campo obligatorio cuando exista remisión de la víctima. 30
70 Fecha de aceptación Campo obligatorio cuando exista remisión de la víctima. Formato
DD/MM/AAAA
```
#### 10

```
71 Hora de aceptación Campo obligatorio cuando exista remisión de la víctima. Formato HH:MM
(24 Horas)
```
#### 5

```
72 Código de habilitación
del prestador de
servicios de salud que
recibe.
Campo obligatorio cuando exista remisión de la víctima.
Registre el código de habilitación de la IPS que recibe.
```
#### 12

```
73 Profesional que recibe Campo obligatorio cuando exista remisión de la víctima.
Registre el primer nombre y apellido del profesional de la salud que
recibe el usuario en remisión.
```
#### 60

```
74 Placa ambulancia que
realiza el traslado
interinstitucional
Campo obligatorio cuando exista remisión de la víctima. 6
X. Transporte y movilización de la víctima (La información se convierte en obligatoria siempre y cuando exista movilización de
víctima).
75 Placa ambulancia
traslado primario
Campo obligatorio cuando se cobre traslado primario.
Número de placa del vehículo que transporta la víctima.
```
#### 6

```
76 Transporte de la víctima
desde el sitio del evento
Campo obligatorio cuando se cobre traslado primario.
Escribir con claridad el lugar o dirección de donde se recoge la
víctima. Sólo se admite nombre de lugar cuando en el sitio no existe
nomenclatura.
```
#### 40

```
77 Transporte de la víctima
hasta el fin del recorrido
Campo obligatorio cuando se cobre traslado primario.
Escribir con claridad el lugar o dirección hasta donde se traslada la
víctima. Sólo se admite nombre de lugar cuando en el sitio no existe
nomenclatura.
```
#### 40

```
78 Tipo de servicio del
transporte
Campo obligatorio cuando se cobre traslado primario, de acuerdo
con lo definido en la Resolución 3100 de 2019.
1 = Transporte básico
2 = Transporte medicalizado
```
#### 1, 2 1

```
79 Zona donde recoge
víctima
Campo no obligatorio. U, R 1
XI. Certificación de la atención medica de la víctima como prueba del accidente o evento.
```
80 Fecha de ingreso Campo obligatorio. (^) Formato
DD/MM/AAAA

#### 10

```
81 Hora de ingreso Campo obligatorio. Formato HH:MM
(24 Horas)
```
#### 5

```
82 Fecha de egreso Campo obligatorio. Formato
DD/MM/AAAA
```
#### 10

```
83 Hora de egreso Campo obligatorio. Formato HH:MM
(24 Horas)
```
#### 5

```
84 Código de diagnóstico
principal de ingreso
Campo obligatorio.
Código del diagnóstico al ingreso de la víctima, según la
clasificación internacional de enfermedades vigente
Codificación CIE- 10 4
```

Columna
Concepto
Descripción
Valores permitidos
Longitud
85 Código de diagnóstico
de ingreso asociado 1
Código del diagnóstico al ingreso de la víctima, según la
clasificación internacional de enfermedades vigente.
Codificación CIE- 10 4
86 Código de diagnóstico
de ingreso asociado 2
Código del diagnóstico al ingreso de la víctima, según la
clasificación internacional de enfermedades vigente.
Codificación CIE- 10 4
87 Código diagnóstico
principal de egreso
Campo obligatorio.
Código del diagnóstico al egreso de la víctima, según la
clasificación internacional de enfermedades vigente
Codificación CIE- 10 4
88 Código de diagnóstico
de egreso asociado 1
Código del diagnóstico al egreso de la víctima, según la
clasificación internacional de enfermedades vigente.
Codificación CIE- 10 4
89 Código de diagnóstico
de egreso asociado 2
Código del diagnóstico al egreso de la víctima, según la
clasificación internacional de enfermedades vigente.
Codificación CIE- 10 4
XII. Datos del médico o profesional de la salud tratante.
90 Primer apellido del
médico o profesional de
la salud
Campo obligatorio, registre el primer apellido del médico o
profesional de la salud, esta información deberá corresponder con
la registrada en RETHUS

#### 20

91 Segundo apellido del
médico o profesional de
la salud

#### 30

92 Primer nombre del
médico o profesional de
la salud
Campo obligatorio, registre el primer nombre del médico o
profesional de la salud, esta información deberá corresponder con
la registrada en RETHUS

#### 20

93 Segundo nombre del
médico o profesional de
la salud

#### 30

94 Tipo de documento de
identidad del médico o
profesional de la salud
Campo obligatorio.
CC = Cédula de ciudadanía
CE = Cédula de extranjería
PA= Pasaporte
PE= Permiso Especial de Permanencia
PT= Permiso por Protección Temporal

#### CC, CE, PE, PA, PT 2

95 Número de documento
de identidad del médico
o profesional de la salud
Campo obligatorio, esta información deberá corresponder con la
registrada en RETHUS

#### 16

96 Número de registro del
médico
Campo obligatorio, esta información deberá corresponder con la
registrada en RETHUS

#### 16

XIII. Amparos que reclama.
97 Total, facturado por
amparo de gastos
médicos quirúrgicos
Campo obligatorio.
No utilizar ningún tipo de separador de miles y no debe incluir
decimales, este campo debe coincidir con la sumatoria de valores
facturados del FURIPS 2, exceptuando los gastos de transporte
primario.
Mayor o igual a cero 15
98 Total, reclamado por
amparo de gastos
médicos quirúrgicos
Campo obligatorio.
No utilizar ningún tipo de separador de miles y no debe incluir
decimales, este campo debe coincidir con la sumatoria de valores
reclamados del FURIPS 2, exceptuando los gastos de transporte
primario.
Mayor o igual a cero 15
99 Total, facturado por
amparo de gastos de
transporte y movilización
de la víctima
Campo obligatorio.
No utilizar ningún tipo de separador de miles y no debe incluir
decimales, este campo debe coincidir con los gastos facturados de
transporte primario en el FURIPS 2.
Mayor o igual a cero 15
100 Total, reclamado por
amparo de gastos de
Campo obligatorio. Mayor o igual a cero 15


```
Columna
Concepto
Descripción
Valores permitidos
Longitud
```
### transporte^ y^ movilización^

```
de la víctima
No utilizar ningún tipo de separador de miles y no debe incluir
decimales, no debe incluir decimales, este campo debe coincidir
con los gastos reclamados de transporte primario en el FURIPS 2.
XIV. Declaración de la institución prestadora de servicios de salud.
101 Manifestación de
servicios habilitados
Campo obligatorio. La IPS reclamante y quien la representa
legalmente, certifica que los servicios facturados se encuentran
habilitados para la fecha de prestación de servicio y que fueron
prestados al paciente.
NO = 0
SI = 1
```
#### 0, 1 3

### 102 Descripción del evento Descripción breve del evento catastrófico o accidente de transito 1000




