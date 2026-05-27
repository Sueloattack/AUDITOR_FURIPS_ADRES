<?php

declare(strict_types=1);

namespace App\Domain\Validation\Services;

use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

final class FuripsPlanoValidator
{
    private const RGO_ALLOWED = ['', '0', '1', '6'];
    private const TIPO_DOC_VICTIMA_ALLOWED = ['CC', 'CE', 'CN', 'PA', 'RC', 'TI', 'AS', 'MS', 'CD', 'SC', 'DE', 'PE', 'PT'];
    private const SEXO_ALLOWED = ['F', 'M', 'O'];
    private const NATURALEZA_ALLOWED = ['01', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12', '13', '14', '15', '16', '17', '25', '26', '27'];
    private const ESTADO_ASEGURAMIENTO_ALLOWED = ['1', '2', '3', '4', '6', '7', '8'];
    private const TIPO_VEHICULO_ALLOWED = ['1', '2', '3', '4', '5', '6', '7', '8', '10', '14', '17', '19', '20', '21', '22'];
    private const COMPLEJIDAD_ALLOWED = ['1', '2', '3'];
    private const SERVICIOS_HABILITADOS_ALLOWED = ['0', '1'];
    private const TIPO_SERVICIO_ALLOWED = ['1', '2', '3', '4', '5', '6', '7', '8'];

    /** @var array<int, array<string, mixed>> */
    private array $findings = [];

    /** @var array{passed:int,advertencias:int,errors:int} */
    private array $counts = ['passed' => 0, 'advertencias' => 0, 'errors' => 0];

    public function __construct(
        private readonly FuripsCsvParser $parser,
        private readonly PdfSupportTextExtractor $pdfSupportTextExtractor,
    ) {
    }

    /**
     * @param callable(string, string): void $logger
     * @return array<string, mixed>
     */
    public function handle(string $jobId, string $furips1StoragePath, string $furips2StoragePath, array $invoiceFiles, callable $logger): array
    {
        $startedAt = microtime(true);
        $this->findings = [];
        $this->counts = ['passed' => 0, 'advertencias' => 0, 'errors' => 0];

        $logger('--- Iniciando Validación Pre-Envío Job ' . $jobId . ' ---', 'INFO');

        $furips1Rows = $this->parser->parse(Storage::disk('local')->path($furips1StoragePath), Furips1Schema::COLUMN_COUNT) ?? [];
        $furips2Rows = $this->parser->parse(Storage::disk('local')->path($furips2StoragePath), Furips2Schema::COLUMN_COUNT) ?? [];

        $logger(sprintf('[VALIDADOR] FURIPS1: %d líneas, FURIPS2: %d líneas.', count($furips1Rows), count($furips2Rows)), 'INFO');

        if ($furips1Rows === []) {
            $this->add('B01', 'ESTRUCTURA_F1', 'ERROR', '022', mensaje: 'FURIPS1 está vacío o no se pudo leer.');
        }

        if ($furips2Rows === []) {
            $this->add('C01', 'ESTRUCTURA_F2', 'ERROR', '022', mensaje: 'FURIPS2 está vacío o no se pudo leer.');
        }

        $facturasF1 = [];
        $consecutivosF1 = [];
        foreach ($furips1Rows as $row) {
            $factura = $this->parser->field($row, Furips1Schema::INDEX_FACTURA);
            if ($factura !== '') {
                $facturasF1[$factura] = $row;
            }

            $consecutivo = $this->parser->field($row, 3);
            if ($consecutivo !== '') {
                $consecutivosF1[$consecutivo] = true;
            }
        }

        $this->validateF1($furips1Rows);
        $logger('[VALIDADOR] Estructura FURIPS1 validada.', 'INFO');

        $this->validateF2($furips2Rows, $consecutivosF1);
        $logger('[VALIDADOR] Estructura FURIPS2 validada.', 'INFO');

        $this->validateCrossTotals($furips1Rows, $furips2Rows, $facturasF1);
        $logger('[VALIDADOR] Coherencia F1<->F2 validada.', 'INFO');

        $pdfCoverage = $this->validateInvoicePdfCoverage(array_keys($facturasF1), $invoiceFiles);

        $reportPath = $this->writeValidationReport($jobId);
        $duration = $this->formatDuration(microtime(true) - $startedAt);
        $summaryByInvoice = $this->buildSummaryByInvoice();

        return [
            'job_id' => $jobId,
            'status' => 'completed',
            'error' => '',
            'total_rules_executed' => count($this->findings),
            'passed' => $this->counts['passed'],
            'advertencias' => $this->counts['advertencias'],
            'errors' => $this->counts['errors'],
            'warnings' => $this->counts['advertencias'],
            'findings' => $this->findings,
            'resumen_por_factura' => $summaryByInvoice,
            'pdf_files_received' => $pdfCoverage['pdf_files_received'],
            'pdf_facturas_cubiertas' => $pdfCoverage['pdf_facturas_cubiertas'],
            'pdf_facturas_cubiertas_por_texto' => $pdfCoverage['pdf_facturas_cubiertas_por_texto'],
            'duracion_humana' => $duration,
            'reporte_validacion' => $reportPath,
        ];
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function validateF1(array $rows): void
    {
        foreach ($rows as $lineNumber => $row) {
            $factura = $this->parser->field($row, Furips1Schema::INDEX_FACTURA);

            $this->inArrayRule('B02', 'ESTRUCTURA_F1', 'ERROR', '022', $this->parser->field($row, 1), self::RGO_ALLOWED, $factura, $lineNumber + 1, 'RGO', 'RGO no permitido.');
            $this->inArrayRule('B03', 'ESTRUCTURA_F1', 'ERROR', '022', $this->parser->field($row, 9), self::TIPO_DOC_VICTIMA_ALLOWED, $factura, $lineNumber + 1, 'Tipo Doc Víctima', 'Tipo documento víctima no válido.');
            $this->inArrayRule('B04', 'ESTRUCTURA_F1', 'ERROR', '022', $this->parser->field($row, 13), self::SEXO_ALLOWED, $factura, $lineNumber + 1, 'Sexo', 'Sexo no válido.');

            $naturaleza = $this->parser->field($row, 19);
            if ($naturaleza !== '' && !in_array($naturaleza, self::NATURALEZA_ALLOWED, true)) {
                $this->add('B05', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Naturaleza Evento', valorActual: $naturaleza, mensaje: 'Naturaleza evento no válida.');
            }

            $estadoAseguramiento = $this->parser->field($row, 27);
            if ($estadoAseguramiento !== '' && !in_array($estadoAseguramiento, self::ESTADO_ASEGURAMIENTO_ALLOWED, true)) {
                $this->add('B06', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Estado Aseguramiento', valorActual: $estadoAseguramiento, mensaje: 'Estado aseguramiento no válido.');
            }

            $tipoVehiculo = $this->parser->field($row, 30);
            if ($tipoVehiculo !== '' && !in_array($tipoVehiculo, self::TIPO_VEHICULO_ALLOWED, true)) {
                $this->add('B07', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Tipo Vehículo', valorActual: $tipoVehiculo, mensaje: 'Tipo vehículo no válido.');
            }

            $complejidad = $this->parser->field($row, 38);
            if ($complejidad !== '' && !in_array($complejidad, self::COMPLEJIDAD_ALLOWED, true)) {
                $this->add('B08', 'ESTRUCTURA_F1', 'ADVERTENCIA', '2108', factura: $factura, linea: $lineNumber + 1, campo: 'Complejidad Quirúrgica', valorActual: $complejidad, mensaje: 'Complejidad quirúrgica fuera de catálogo.');
            }

            $serviciosHabilitados = $this->parser->field($row, 100);
            if (!in_array($serviciosHabilitados, self::SERVICIOS_HABILITADOS_ALLOWED, true)) {
                $this->add('B09', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Servicios Habilitados', valorActual: $serviciosHabilitados, mensaje: 'Campo 101 debe ser 0 o 1.');
            }

            if (in_array($estadoAseguramiento, ['1', '4', '6'], true)) {
                foreach ([29 => 'Placa', 31 => 'Código Aseguradora', 32 => 'Póliza', 33 => 'Fecha Inicio', 34 => 'Fecha Fin'] as $index => $field) {
                    if ($this->parser->field($row, $index) === '') {
                        $this->add('B10', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: $field, mensaje: 'Campo obligatorio vacío para vehículo asegurado.');
                    }
                }
            }

            if ($naturaleza === '01') {
                if ($this->parser->field($row, 35) === '') {
                    $this->add('B11', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Radicado SIRAS', mensaje: 'Obligatorio para accidente de tránsito.');
                }
                if ($this->parser->field($row, 18) === '') {
                    $this->add('B12', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Condición Víctima', mensaje: 'Obligatorio para accidente de tránsito.');
                }
            }

            if ($this->parser->field($row, 41) === '1' && $this->toInt($this->parser->field($row, 42)) <= 0) {
                $this->add('B13', 'ESTRUCTURA_F1', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Días UCI', valorActual: $this->parser->field($row, 42), mensaje: 'Debe ser mayor que cero cuando se reporta UCI.');
            }
        }
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<string, bool> $consecutivosF1
     */
    private function validateF2(array $rows, array $consecutivosF1): void
    {
        foreach ($rows as $lineNumber => $row) {
            $factura = $this->parser->field($row, Furips2Schema::INDEX_FACTURA);
            $consecutivo = $this->parser->field($row, Furips2Schema::INDEX_CONSECUTIVO);
            $tipoServicio = $this->parser->field($row, Furips2Schema::INDEX_TIPO);
            $cantidad = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_CANTIDAD));
            $valorUnitario = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_UNITARIO));
            $valorFacturado = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL));
            $valorReclamado = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
            $codigo = $this->parser->field($row, Furips2Schema::INDEX_CODIGO);

            if ($factura === '') {
                $this->add('C02', 'ESTRUCTURA_F2', 'ERROR', '022', linea: $lineNumber + 1, campo: 'Número Factura', mensaje: 'Número de factura obligatorio.');
            }

            if (!isset($consecutivosF1[$consecutivo])) {
                $this->add('C03', 'ESTRUCTURA_F2', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Consecutivo', valorActual: $consecutivo, mensaje: 'Consecutivo F2 no existe en F1.');
            }

            if (!in_array($tipoServicio, self::TIPO_SERVICIO_ALLOWED, true)) {
                $this->add('C04', 'ESTRUCTURA_F2', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Tipo Servicio', valorActual: $tipoServicio, mensaje: 'Tipo de servicio no válido.');
            }

            if ($cantidad < 0 || $valorUnitario < 0 || $valorFacturado < 0 || $valorReclamado < 0) {
                $this->add('C05', 'ESTRUCTURA_F2', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, mensaje: 'Campos numéricos F2 no pueden ser negativos.');
            }

            if ($cantidad * $valorUnitario !== $valorFacturado) {
                $this->add('C06', 'ESTRUCTURA_F2', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'V. Facturado', valorActual: (string) $valorFacturado, valorEsperado: (string) ($cantidad * $valorUnitario), mensaje: 'Cantidad * VU debe ser igual a V. Facturado.');
            }

            if ($valorReclamado > $valorFacturado) {
                $this->add('C07', 'ESTRUCTURA_F2', 'ERROR', '022', factura: $factura, linea: $lineNumber + 1, campo: 'V. Reclamado', valorActual: (string) $valorReclamado, valorEsperado: (string) $valorFacturado, mensaje: 'V. Reclamado no puede superar V. Facturado.');
            }

            if (in_array($tipoServicio, ['3', '4', '5', '7', '8'], true) && $codigo !== '') {
                $this->add('C08', 'ESTRUCTURA_F2', 'ADVERTENCIA', '022', factura: $factura, linea: $lineNumber + 1, campo: 'Código Servicio', valorActual: $codigo, mensaje: 'El código debería venir vacío para este tipo de servicio.');
            }
        }
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<string, array<int, string>> $facturasF1
     */
    private function validateCrossTotals(array $furips1Rows, array $furips2Rows, array $facturasF1): void
    {
        $sumas = [];

        foreach ($furips2Rows as $row) {
            $factura = $this->parser->field($row, Furips2Schema::INDEX_FACTURA);
            if ($factura === '') {
                continue;
            }

            $tipo = $this->parser->field($row, Furips2Schema::INDEX_TIPO);
            $valorFacturado = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL));
            $valorReclamado = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));

            if (!isset($sumas[$factura])) {
                $sumas[$factura] = ['med_ft' => 0, 'med_rec' => 0, 'tra_ft' => 0, 'tra_rec' => 0];
            }

            if ($tipo === '3') {
                $sumas[$factura]['tra_ft'] += $valorFacturado;
                $sumas[$factura]['tra_rec'] += $valorReclamado;
                continue;
            }

            $sumas[$factura]['med_ft'] += $valorFacturado;
            $sumas[$factura]['med_rec'] += $valorReclamado;
        }

        foreach ($sumas as $factura => $totals) {
            if (!isset($facturasF1[$factura])) {
                continue;
            }

            $f1 = $facturasF1[$factura];
            $expectedMedFt = $this->toInt($this->parser->field($f1, 96));
            $expectedMedRec = $this->toInt($this->parser->field($f1, 97));
            $expectedTraFt = $this->toInt($this->parser->field($f1, 98));
            $expectedTraRec = $this->toInt($this->parser->field($f1, 99));

            if ($expectedMedFt !== $totals['med_ft']) {
                $this->add('D01', 'COHERENCIA_F1_F2', 'ERROR', '022', factura: $factura, campo: 'F1[96]', valorActual: (string) $expectedMedFt, valorEsperado: (string) $totals['med_ft'], mensaje: 'F1[96] no coincide con la suma facturada médica de F2.');
            }

            if ($expectedMedRec !== $totals['med_rec']) {
                $this->add('D02', 'COHERENCIA_F1_F2', 'ERROR', '022', factura: $factura, campo: 'F1[97]', valorActual: (string) $expectedMedRec, valorEsperado: (string) $totals['med_rec'], mensaje: 'F1[97] no coincide con la suma reclamada médica de F2.');
            }

            if ($expectedTraFt !== $totals['tra_ft']) {
                $this->add('D03', 'COHERENCIA_F1_F2', 'ERROR', '022', factura: $factura, campo: 'F1[98]', valorActual: (string) $expectedTraFt, valorEsperado: (string) $totals['tra_ft'], mensaje: 'F1[98] no coincide con la suma facturada de transporte en F2.');
            }

            if ($expectedTraRec !== $totals['tra_rec']) {
                $this->add('D04', 'COHERENCIA_F1_F2', 'ERROR', '022', factura: $factura, campo: 'F1[99]', valorActual: (string) $expectedTraRec, valorEsperado: (string) $totals['tra_rec'], mensaje: 'F1[99] no coincide con la suma reclamada de transporte en F2.');
            }
        }
    }

    private function writeValidationReport(string $jobId): string
    {
        $directory = sprintf('jobs/%s/processed', $jobId);
        Storage::disk('local')->makeDirectory($directory);
        $path = sprintf('%s/reporte_validacion_%s.csv', $directory, $jobId);
        $absolutePath = Storage::disk('local')->path($path);

        $handle = fopen($absolutePath, 'w');
        if ($handle === false) {
            throw new RuntimeException('No se pudo crear el reporte de validación.');
        }

        fputcsv($handle, ['Rule ID', 'Categoría', 'Severidad', 'Código Glosa', 'Factura', 'Línea', 'Campo', 'Valor Actual', 'Valor Esperado', 'Mensaje', 'Sugerencia']);
        foreach ($this->findings as $finding) {
            fputcsv($handle, [
                $finding['rule_id'] ?? '',
                $finding['category'] ?? '',
                $finding['severity'] ?? '',
                $finding['glosa_code'] ?? '',
                $finding['factura'] ?? '',
                $finding['linea'] ?? '',
                $finding['campo'] ?? '',
                $finding['valor_actual'] ?? '',
                $finding['valor_esperado'] ?? '',
                $finding['mensaje'] ?? '',
                $finding['sugerencia'] ?? '',
            ]);
        }
        fclose($handle);

        return $path;
    }

    /**
     * @param array<int, string> $facturasF1
     * @param array<int, string> $invoiceFiles
     * @return array{pdf_files_received:int,pdf_facturas_cubiertas:int,pdf_facturas_cubiertas_por_texto:int}
     */
    private function validateInvoicePdfCoverage(array $facturasF1, array $invoiceFiles): array
    {
        if ($invoiceFiles === []) {
            return ['pdf_files_received' => 0, 'pdf_facturas_cubiertas' => 0, 'pdf_facturas_cubiertas_por_texto' => 0];
        }

        $coveredInvoices = [];
        $coveredByPdfText = 0;

        foreach ($invoiceFiles as $invoiceFile) {
            $factura = $this->extractInvoiceFromPdfPath($invoiceFile);
            $source = 'filename';
            $hasExtractableText = false;

            if ($factura === null) {
                $analysis = $this->pdfSupportTextExtractor->inferInvoice(
                    Storage::disk('local')->path($invoiceFile),
                    $facturasF1,
                );
                $factura = $analysis['invoice'];
                $source = $analysis['source'];
                $hasExtractableText = $analysis['has_extractable_text'];
            }

            if ($factura === null) {
                $this->add(
                    'P02',
                    'PDF_SOPORTE',
                    'ADVERTENCIA',
                    'OCR',
                    campo: 'Archivo PDF',
                    valorActual: basename($invoiceFile),
                    mensaje: $hasExtractableText
                        ? 'Se extrajo texto del PDF, pero no se pudo asociar automaticamente a una factura del lote.'
                        : 'No se pudo inferir una factura ni por nombre ni por texto embebido del PDF; el OCR de imagen aun esta pendiente.',
                );
                continue;
            }

            $coveredInvoices[$factura] = true;
            if ($source === 'pdf_text') {
                $coveredByPdfText++;
            }
        }

        foreach ($facturasF1 as $factura) {
            if (!isset($coveredInvoices[$factura])) {
                $this->add(
                    'P01',
                    'PDF_SOPORTE',
                    'ADVERTENCIA',
                    'OCR',
                    factura: $factura,
                    campo: 'PDF Factura',
                    mensaje: 'La factura no tiene un PDF de soporte reconocible por nombre dentro de los archivos cargados.',
                );
            }
        }

        return [
            'pdf_files_received' => count($invoiceFiles),
            'pdf_facturas_cubiertas' => count($coveredInvoices),
            'pdf_facturas_cubiertas_por_texto' => $coveredByPdfText,
        ];
    }

    /**
     * @return array<string, array<string, mixed>>
     */
    private function buildSummaryByInvoice(): array
    {
        $summary = [];
        foreach ($this->findings as $finding) {
            $factura = (string) ($finding['factura'] ?? 'GLOBAL');
            if ($factura === '') {
                $factura = 'GLOBAL';
            }

            if (!isset($summary[$factura])) {
                $summary[$factura] = ['errors' => 0, 'warnings' => 0, 'findings' => []];
            }

            if (($finding['severity'] ?? '') === 'ERROR') {
                $summary[$factura]['errors']++;
            }

            if (($finding['severity'] ?? '') === 'ADVERTENCIA') {
                $summary[$factura]['warnings']++;
            }

            $summary[$factura]['findings'][] = $finding;
        }

        return $summary;
    }

    private function extractInvoiceFromPdfPath(string $invoiceFile): ?string
    {
        $baseName = mb_strtoupper(pathinfo($invoiceFile, PATHINFO_FILENAME));
        if (preg_match('/(?:^|_)([A-Z]{2,}\d{3,})(?:_|$)/', $baseName, $matches) === 1) {
            return $matches[1];
        }

        return null;
    }

    /**
     * @param array<int, string> $allowedValues
     */
    private function inArrayRule(string $ruleId, string $category, string $severity, string $glosaCode, string $value, array $allowedValues, string $factura, int $linea, string $campo, string $message): void
    {
        if (!in_array($value, $allowedValues, true)) {
            $this->add($ruleId, $category, $severity, $glosaCode, factura: $factura, linea: $linea, campo: $campo, valorActual: $value, mensaje: $message);
            return;
        }

        $this->counts['passed']++;
    }

    private function add(
        string $ruleId,
        string $category,
        string $severity,
        string $glosaCode,
        string $factura = '',
        ?int $linea = null,
        string $campo = '',
        string $valorActual = '',
        string $valorEsperado = '',
        string $mensaje = '',
        string $sugerencia = ''
    ): void {
        if ($severity === 'ERROR') {
            $this->counts['errors']++;
        } elseif ($severity === 'ADVERTENCIA') {
            $this->counts['advertencias']++;
        } else {
            $this->counts['passed']++;
        }

        $this->findings[] = [
            'rule_id' => $ruleId,
            'category' => $category,
            'severity' => $severity,
            'glosa_code' => $glosaCode,
            'factura' => $factura,
            'linea' => $linea,
            'campo' => $campo,
            'valor_actual' => $valorActual,
            'valor_esperado' => $valorEsperado,
            'mensaje' => $mensaje,
            'sugerencia' => $sugerencia,
        ];
    }

    private function toInt(string $value): int
    {
        return is_numeric($value) ? (int) round((float) $value) : 0;
    }

    private function formatDuration(float $seconds): string
    {
        $total = max(0, (int) round($seconds));
        $hours = intdiv($total, 3600);
        $minutes = intdiv($total % 3600, 60);
        $remainingSeconds = $total % 60;
        $parts = [];

        if ($hours > 0) {
            $parts[] = sprintf('%dh', $hours);
        }
        if ($minutes > 0) {
            $parts[] = sprintf('%dmin', $minutes);
        }
        if ($remainingSeconds > 0 || $parts === []) {
            $parts[] = sprintf('%dseg', $remainingSeconds);
        }

        return implode(' ', $parts);
    }
}