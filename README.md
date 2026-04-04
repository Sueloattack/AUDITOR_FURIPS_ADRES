# AUDITOR FURIPS ADRES V4.0 🚀

Sistema inteligente de auditoría y corrección automatizada para reclamaciones FURIPS ante la ADRES. Utiliza Inteligencia Artificial (gpt-5.4-mini Vision) y procesamiento de lenguaje natural para validar facturas físicas contra registros magnéticos, asegurando la integridad de los bloques quirúrgicos y minimizando las glosas.

## 📁 Organización del Proyecto

La estructura del código está diseñada de forma modular para separar la lógica de negocio, el procesamiento de datos y la interfaz de usuario:

```text
AUDITOR_FURIPS_ADRES/
├── app.py                  # Servidor Flask y API REST (Punto de entrada)
├── pipeline.py             # Orquestador principal del proceso de auditoría
├── config.py               # Configuraciones globales y variables de entorno
├── Analizar/               # Scripts y documentos de reconstrucción y análisis offline
├── services/               # Lógica central del sistema
│   ├── ai_extractor.py     # Extracción de datos con GPT-4o Vision
│   ├── glosa_2108_processor.py  # Procesador dedicado para glosa 2108
│   ├── ocr_service.py      # Procesamiento de PDFs e imágenes
│   ├── post_reforzar_2108_v2.py # Post-procesador 2108 v2 para promoción y refuerzo
│   ├── surgical_writer.py  # Reorganización y corrección de bloques quirúrgicos
│   ├── validator.py        # Validaciones de integridad y normalización
│   ├── glosa_router.py     # Lógica de ruteo y manejo de discrepancias
│   └── *_processor.py      # Lectores de archivos FURIPS 1, 2 y Excel
├── database/               # Conexión y persistencia de datos (SQL)
├── schemas/                # Definición de estructuras de datos FURIPS
├── templates/              # Interfaz web (HTML/Jinja2)
├── scripts/                # Scripts de utilidad y pruebas masivas
├── uploads/                # Almacenamiento temporal de archivos subidos
├── outputs/                # Generación de FURIPS corregidos (.txt)
├── reports/                # Reportes de auditoría en Excel
└── log/                    # Trazabilidad de operaciones y errores
```

## 🛠️ Lo que llevamos hasta el momento

- **Pipeline Automatizado**: Integración completa desde la subida de archivos hasta la generación del resultado corregido.
- **Extracción Híbrida (IA + OCR)**: Estrategia optimizada que prioriza la extracción de texto para reducir el consumo de tokens, recurriendo a Vision solo cuando es estrictamente necesario.
- **Motor Quirúrgico Avanzado**: Capacidad para reconstruir bloques quirúrgicos (Padre, Cirujano, Anestesiólogo, etc.) basándose en la "Verdad Única" de la factura física.
- **Validación de Reglas de Negocio**: Normalización automática de códigos y validación de valores monetarios.
- **Dashboard de Traceabilidad**: Interfaz web para monitorear el progreso de los "Jobs" en tiempo real vía SSE (Server-Sent Events).

## 📌 Última actualización del repositorio

En esta iteración se incorporaron cambios orientados a endurecer la lógica de auditoría quirúrgica, especialmente para glosa 2108, y a mejorar la trazabilidad de los resultados:

- **Procesador dedicado para glosa 2108**: Se agregó `services/glosa_2108_processor.py` para clasificar casos, bloquear reconstrucciones inseguras, detectar ambigüedad entre bloques y validar cierres quirúrgicos con mayor rigor.
- **Post-procesador 2108 v2**: Se añadió `services/post_reforzar_2108_v2.py` y su integración en pruebas masivas para promover casos con bloque exacto, reforzar bloques mínimos padre → cirujano y generar reportes de pendientes posteriores al pipeline.
- **Reconstrucción y análisis offline**: Se sumaron scripts y documentación en `Analizar/` para reconstrucción de FURIPS2 desde Excel ADRES, cierre metodológico del paquete 31011 y plan operativo para reducción de fallos 2108.
- **Mejoras en reacondicionamiento y reportería**: El flujo de reacondicionamiento ahora valida mejor la cuadratura por factura, controla líneas con decimales y genera salidas más útiles para auditoría y seguimiento.
- **Prueba integral de extremo a extremo**: `scripts/test_gigante.py` quedó preparado para ejecutar reacondicionamiento, auditoría y post-refuerzo 2108 v2 en una sola corrida.
- **Dependencias para extracción PDF**: Se reforzó el stack de lectura de PDF con `pypdf` para soportar el análisis de soportes físicos dentro del post-proceso.

## 🎯 Lo que buscamos lograr (Roadmap)

1. **Optimización de Costos**: Refinar aún más el uso del API de OpenAI mediante técnicas de compresión de imágenes y selección inteligente de páginas.
2. **Eliminación Total de "No Subsanado"**: Ajustar la lógica de identificación de bloques para que el 100% de las discrepancias válidas sean corregidas automáticamente.
3. **Módulo de Análisis Predictivo**: Detectar patrones de glosa recurrentes antes de enviar la reclamación a la ADRES.
4. **Exportación Masiva**: Capacidad para procesar miles de registros en lotes (batch processing) con reportes consolidados de alta gerencia.

## 🚀 Instalación y Uso

1. Clonar el repositorio.
2. Crear un entorno virtual: `python -m venv venv`.
3. Instalar dependencias: `pip install -r requirements.txt`.
4. Configurar el archivo `.env` con las credenciales de base de datos y `OPENAI_API_KEY`.
5. Ejecutar el servidor: `python app.py`.
6. Acceder a `http://localhost:5050`.

---
*Desarrollado para la optimización de procesos de salud.*
