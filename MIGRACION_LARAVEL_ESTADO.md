# Estado de migracion a Laravel

## Estado real al cierre de esta fase

- La migracion HTTP principal ya quedo hecha en Laravel y la entrada operativa del sistema ya no depende de Flask.
- La migracion funcional NO puede marcarse como terminada todavia sin falsear el estado del proyecto.
- Lo ya resuelto permite operar el sistema por web, reacondicionar, auditar, validar, descargar artefactos y trabajar por localhost o por IP local.
- Lo que sigue pendiente de verdad es: OCR de imagen real sobre PDF escaneado, integracion OpenAI, cierre total de heuristicas legacy en reacondicionamiento/auditoria y ampliar Furips Previ mas alla de sus reglas iniciales.
- Validacion ejecutada al cierre de esta fase: existe una prueba feature nueva para `POST /api/previ` ademas de la suite previa del sistema.

## Ya migrado

- Bootstrap Laravel 11 funcionando en PHP 8.2.7 Win32.
- Endpoints base de sistema: `status`, `test-db`.
- Endpoints base de jobs: `upload`, `jobs`, `jobs/{jobId}`, `progress/{jobId}`, `download/{jobId}/{fileType}`.
- Endpoint `POST /api/reacondicionar/{jobId}` implementado en PHP con motor inicial propio.
- Endpoint `POST /api/validar` implementado en PHP con validaciones base de Circular 022 y reporte CSV descargable.
- Endpoint `POST /api/previ` implementado en PHP para recibir un ZIP de FURIPS, aplicar correcciones soportadas desde `Consolidado.csv`, devolver un ZIP corregido y emitir un reporte CSV de motivos corregidos/omitidos.
- Endpoint `POST /api/process/{jobId}` implementado en PHP con orquestación de job, salidas finales, reportería base, ruta determinística 2103 sobre FURIPS1, cambio de tipo de servicio para 2110 y 2108 no quirúrgica, y reconstrucción quirúrgica 2108 con soporte MySQL base para honorarios/tarifas/renombres.
- Persistencia de jobs y artefactos en `storage/app/private/jobs`.
- Parser de FURIPS TXT en PHP.
- Esquemas FURIPS 1 y FURIPS 2 en PHP.
- Lector Excel ADRES en PHP, con soporte para encabezados desplazados y hojas variables.
- Ruta web principal `GET /` portada a una interfaz operativa basada en el `index` legacy, con tabs de auditoria, validador y Furips Previ, carga de archivos, progreso y descargas.
- Acceso limpio por Apache/Laragon mediante `http://localhost/auditor-furips-adres/` y acceso por IP local mediante alias.
- Script `scripts/serve-x86.ps1` para levantar el servidor embebido con el PHP 8.2.7 Win32 correcto.
- Scripts `scripts/setup-queue-x86.ps1` y `scripts/queue-work-x86.ps1` para preparar las tablas de cola en MySQL y ejecutar el worker de Laravel con PHP x86.
- Pruebas automatizadas del lector Excel y del flujo base de jobs.
- Validacion de `2108` quirurgica ampliada para inferir el bloque desde el honorario aunque el texto de la glosa no traiga `39xxx CIRUJANO` explicito.
- `POST /api/validar` ampliado para usar los PDFs cargados como cobertura minima por factura, resolviendo la factura por nombre o por texto embebido cuando el PDF trae texto extraible.
- `POST /api/reacondicionar/{jobId}`, `POST /api/process/{jobId}` y `POST /api/validar` ya pueden ejecutarse en colas reales de Laravel fuera del request HTTP.

## Alcance actual del reacondicionamiento PHP

- Ya hace lectura real del Excel ADRES, filtrado por facturas objetivo, cálculo de objetivo `glosado|reclamado|auto`, actualización base de FURIPS1 y generación de artefactos descargables.
- Ya guarda `preprocess_result`, logs y rutas reacondicionadas en el job persistido.
- Ya expone progreso por SSE con el estado y logs persistidos del job.
- Ya selecciona líneas FURIPS2 por glosa en casos parciales, usando `Consecutivo Item`, código, descripción y preservación de líneas padre de valor cero.
- Ya incorpora una deduplicación inicial heredada del legacy para no sobreconsumir exactos `3101/3201` y para ignorar `4308` exacta coexistente cuando ya existe una parcial del mismo grupo.
- Ya reconstruye una base quirúrgica funcional dentro de `process`, incluyendo grupo quirúrgico, descripciones `GRUPO XX`, componentes auxiliares por porcentaje tarifario y actualización de FURIPS1 `[96]` y `[97]` para las facturas intervenidas.
- Todavía NO replica todas las heurísticas avanzadas de clustering/economía del legacy ni cierra todos los casos ambiguos donde el padre debe inferirse indirectamente; el resultado sigue marcado como `motor_php_estado=parcial`.

## Alcance actual de Furips Previ

- Ya recibe un archivo `.zip` con lotes `*_FURIPS1.txt` y `*_FURIPS2.txt`.
- Ya usa `Consolidado.csv` subido por el usuario o, si no se adjunta, el archivo `Consolidado.csv` en la raiz del proyecto.
- Ya corrige automaticamente estos motivos soportados hoy:
	- `El [Código CUPS del procedimiento quirúrgico principal (40)] [...] no se encuentra dentro de la tabla de referencia CUPS.`: vacía el campo 40 de FURIPS1.
	- `[Se prestó servicio UCI (42)] es campo vacío o no permitido.`: fuerza `0` en el campo 42 de FURIPS1.
- Ya genera un ZIP corregido y un `reporte_previ_*.csv` con motivos `corregido` u `omitido`.
- Todavía NO corrige de forma automática los motivos que requieren inferencia clínica, cruce de fuentes o reglas no expresadas con suficiente precisión en `circular022.md`; esos casos se reportan como omitidos.

## Como visualizar detalladamente el sistema

### Opcion 1: visualizar por Apache/Laragon con URL limpia

1. Asegura que Apache de Laragon este iniciado.
2. Abre en el navegador: `http://localhost/auditor-furips-adres/`
3. Si vas a entrar desde otra maquina de tu red local, abre: `http://192.168.1.10/auditor-furips-adres/`
4. La pantalla correcta debe mostrar el titulo `Auditor FURIPS ADRES V4.0` y la interfaz con tabs `Auditoria`, `Validador Pre-Envio` y `Furips Previ`.
5. Para verificar que el backend esta vivo, abre tambien: `http://localhost/auditor-furips-adres/api/status`

### Opcion 2: visualizar por servidor embebido de Laravel

1. Abre PowerShell en la raiz del proyecto.
2. Ejecuta: `./scripts/setup-queue-x86.ps1`
3. En una consola deja corriendo: `./scripts/queue-work-x86.ps1`
4. En otra consola ejecuta: `./scripts/serve-x86.ps1`
5. Abre en el navegador: `http://localhost:8000/`
6. Desde otra maquina de la red local puedes abrir: `http://192.168.1.10:8000/`
7. No uses `php artisan serve` a secas si tu PowerShell sigue resolviendo `php` a la version 8.1.21, porque Composer bloqueara el arranque.

### Como verificar visualmente que todo esta funcionando

1. Abre la portada y confirma que el boton `Probar BD` responde.
2. Carga `FURIPS 1`, `FURIPS 2` y el `Excel de Glosas`.
3. Pulsa `Reacondicionar` y verifica que aparezca la consola de progreso.
4. Cuando termine, confirma que se habiliten las descargas de reacondicionamiento.
5. Pulsa `Comenzar Auditoria` y verifica que aparezcan estadisticas finales y botones de descarga.
6. En la pestaña `Validador Pre-Envio`, carga FURIPS 1 y FURIPS 2, y opcionalmente PDFs, para ver hallazgos y descargar el reporte.
7. En la pestaña `Furips Previ`, carga un ZIP con los pares FURIPS y opcionalmente `Consolidado.csv`; al terminar, descarga el ZIP corregido y el reporte de motivos procesados.

### Rutas utiles para revisar el estado del sistema

- Estado del runtime: `GET /api/status`
- Conexion MySQL: `GET /api/test-db`
- Correccion masiva Previ: `POST /api/previ`
- Lista de jobs: `GET /api/jobs`
- Detalle de un job: `GET /api/jobs/{jobId}`
- Progreso SSE: `GET /api/progress/{jobId}`
- Descargas: `GET /api/download/{jobId}/{fileType}`

## Falta para terminar la migracion funcional

### 1. Endpoints HTTP del programa anterior

- Ninguno de los endpoints principales del Flask original sigue faltando en la capa HTTP.

### 2. Casos de uso de aplicacion

- Completar el caso de uso de reacondicionamiento para reconstrucción económica y estructural completa de FURIPS2.
- Profundizar el caso de uso de auditoria completa sobre FURIPS reacondicionados; hoy el endpoint existe, ya corrige 2103 de ingreso/egreso en FURIPS1, resuelve 2110/2108 no quirúrgica y cubre una parte fuerte de 2108 quirúrgica, pero el `motor_php_estado` sigue en `parcial`.
- Ampliar el caso de uso de validacion Circular 022; hoy cubre reglas estructurales base, coherencia F1/F2 y cobertura minima de PDFs por nombre o texto embebido, pero no OCR de imagen real ni reglas avanzadas del legacy.
- Ampliar el caso de uso de Furips Previ; hoy corrige solo una primera tanda de motivos deterministas del `Consolidado.csv` y aun no reescribe automaticamente motivos como fechas faltantes, registro medico, consistencias clinicas o reparaciones que dependan de otras fuentes.
- Mantener y ampliar la descarga de salidas procesadas finales y reporterías cuando existan resultados más ricos que los CSV actuales.

### 3. Dominio de negocio aun en legacy

- Reacondicionador completo de FURIPS 1 y FURIPS 2.
- Tramos avanzados del pipeline principal de auditoria.
- Router de glosas soportadas.
- Fases avanzadas del validador de planos Circular 022.

### 4. Infraestructura aun en legacy

- OCR de facturas PDF.
- Integracion OpenAI para extraccion y auditoria.
- Reporterias Excel finales de auditoria y validacion; en Laravel por ahora la salida es CSV para compatibilidad con PHP x86.

### 5. Trabajo estructural pendiente

- Definir almacenamiento final de jobs, logs y archivos descargables.
- Reubicar fixtures de ejemplo a una carpeta dedicada para pruebas y evitar archivos sueltos en la raiz.
- Crear una suite de pruebas por endpoint migrado para no romper equivalencia funcional.

## Orden recomendado para cerrar la migracion

1. Completar la reconstrucción real de FURIPS2 dentro del reacondicionador PHP.
2. Profundizar `POST /api/process/{jobId}` hasta cubrir heuristicas economicas y casos ambiguos restantes y pasar de `motor_php_estado=parcial` a completo.
3. Profundizar `POST /api/validar` con OCR de imagen real, reportería avanzada y validaciones equivalentes al legacy.
4. Ampliar `POST /api/previ` para cubrir mas motivos del `Consolidado.csv` usando reglas trazables contra `circular022.md` y otras fuentes confiables del dominio.
5. Migrar OpenAI al flujo Laravel para extracción y auditoría asistida.
6. Cuando esos motores existan, retirar definitivamente el uso operativo de `legacy/`.

## Ubicacion del programa anterior

Todo el codigo Python y Flask del sistema antiguo quedo movido a `legacy/`.