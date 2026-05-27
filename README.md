# AUDITOR FURIPS ADRES - Laravel

Base nueva del proyecto en Laravel 11 sobre PHP 8.2.7 Win32.

## Estado actual

La migracion ya no trabaja en modo mixto dentro de la raiz del repositorio.

- El codigo Python anterior fue movido a `legacy/`.
- El backend nuevo vive en `app/`, `routes/`, `resources/`, `config/`, `bootstrap/` y `public/`.
- Los endpoints Laravel ya disponibles son:
  - `GET /api/status`
  - `GET /api/test-db`
  - `POST /api/upload`
  - `GET /api/jobs`
  - `GET /api/jobs/{jobId}`
  - `GET /api/progress/{jobId}`
  - `GET /api/download/{jobId}/{fileType}`
  - `POST /api/reacondicionar/{jobId}`
  - `POST /api/process/{jobId}`
  - `POST /api/validar`
  - `POST /api/previ`

## Como entrar al programa

- Entrada web principal: `GET /`
- Si usas Laragon/Apache con el alias limpio ya configurado: `http://localhost/auditor-furips-adres/`
- Desde otra maquina de tu red local por Apache: `http://192.168.1.10/auditor-furips-adres/`
- Fallback actual si necesitas entrar por la ruta publicada tradicional: `http://localhost/PRUEBAS%20FURIPS%202/AUDITOR_FURIPS_ADRES/public/`
- Si usas servidor embebido con el PHP correcto: ejecutar `./scripts/serve-x86.ps1`
- Si vas a usar procesamiento asincrono real con colas: ejecutar primero `./scripts/setup-queue-x86.ps1` y luego `./scripts/queue-work-x86.ps1` para preparar y consumir la cola MySQL
- Luego abrir:
  - `http://localhost:8000/` desde la misma maquina
  - `http://TU_IP_LOCAL:8000/` desde otra maquina de la red local

La causa del error de `php artisan serve` era que PowerShell estaba resolviendo `php` a `C:\laragon\bin\php\php-8.1.21-nts-vs16-x86\php.exe`. El script `scripts/serve-x86.ps1` ya fuerza el PHP 8.2.7 Win32 correcto.

## Como visualizar paso a paso

1. Si quieres usar Apache/Laragon, abre `http://localhost/auditor-furips-adres/`.
2. Si quieres usar el servidor embebido, ejecuta `./scripts/serve-x86.ps1` y luego abre `http://localhost:8000/`.
3. Si quieres procesamiento asincrono real, ejecuta antes `./scripts/setup-queue-x86.ps1` y deja abierto `./scripts/queue-work-x86.ps1` en otra consola.
4. Verifica el runtime en `GET /api/status`.
5. Verifica la base de datos con el boton `Probar BD` o con `GET /api/test-db`.
6. En la portada, carga `FURIPS 1`, `FURIPS 2` y el `Excel de Glosas`.
7. Ejecuta `Reacondicionar` y luego `Comenzar Auditoria`.
8. Si solo quieres validar, usa la pestaña `Validador Pre-Envio`.
9. Si quieres corregir un lote completo desde `Consolidado.csv`, usa la pestaña `Furips Previ` con tu ZIP de FURIPS y descarga el ZIP corregido.
10. Revisa `GET /api/jobs` y `GET /api/jobs/{jobId}` para ver el estado y rutas de salida de cada proceso.

## Piezas migradas a PHP

- Esquemas FURIPS 1 y FURIPS 2.
- Parser de TXT FURIPS.
- Infraestructura MySQL y base FoxPro de conectividad.
- Lector Excel ADRES compatible con PHP x86.
- Persistencia de jobs en disco para el flujo HTTP nuevo.
- Reacondicionamiento inicial en PHP para resumen, recorte de facturas objetivo, actualización base de FURIPS1 y salidas descargables.
- Validación inicial Circular 022 en PHP con reporte CSV descargable.
- Validación ampliada con cobertura mínima de PDFs por nombre de factura o por texto embebido en el PDF y advertencias por faltantes.
- Furips Previ inicial en PHP para corregir ZIPs completos con reglas soportadas desde `Consolidado.csv` y generar ZIP final más reporte CSV.
- Endpoint de auditoría final ya expuesto en Laravel con motor PHP parcial, salidas descargables y reportería base.
- Resolución ampliada de 2108 quirúrgica cuando el honorario permite inferir el padre aunque la glosa no traiga `39xxx` en el texto.
- Ruta web principal del sistema con instrucciones de acceso local/red y resumen operativo del backend migrado.
- Procesamiento asincrono real mediante jobs/queues de Laravel con worker dedicado y compatibilidad x86.

## Legado

Todo el programa anterior en Python y Flask quedo bajo `legacy/` para consulta o comparacion puntual durante la migracion.

## Siguiente documento clave

Para ver exactamente que falta por portar, revisar `MIGRACION_LARAVEL_ESTADO.md`.
