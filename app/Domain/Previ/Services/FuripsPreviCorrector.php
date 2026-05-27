<?php

declare(strict_types=1);

namespace App\Domain\Previ\Services;

use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Previ\Contracts\IntelligentPreviCorrectionAdvisor;
use App\Domain\Previ\Contracts\MedicalProfessionalLookup;
use App\Domain\Validation\Services\PdfSupportTextExtractor;
use Illuminate\Support\Facades\Storage;
use RuntimeException;
use ZipArchive;

final class FuripsPreviCorrector
{
    private const FURIPS1_COLUMN_COUNT = 102;
    private const FURIPS2_COLUMN_COUNT = 9;
    private const FACTURA_FIELD_INDEX = 2;
    private const PEDIDO_FIELD_INDEX = 3;
    private const CUPS_PRINCIPAL_INDEX = 39;
    private const UCI_INDEX = 41;
    private const MEDICAL_REGISTRY_INDEX = 95;

    /** @var array<string, array{pedido: string, numd_mprof: string, numr_mprof: string}|null> */
    private array $medicalLookupCache = [];

    public function __construct(
        private readonly FuripsCsvParser $parser,
        private readonly MedicalProfessionalLookup $medicalProfessionalLookup,
        private readonly IntelligentPreviCorrectionAdvisor $intelligentAdvisor,
        private readonly PdfSupportTextExtractor $pdfSupportTextExtractor,
    ) {
    }

    /**
     * @param callable(string, string=): void $logger
     * @return array<string, mixed>
     */
    public function handle(string $jobId, string $zipStoragePath, ?string $csvStoragePath, array $invoiceFiles, callable $logger): array
    {
        $startedAt = microtime(true);
        $zipInputPath = Storage::disk('local')->path($zipStoragePath);
        $csvInputPath = $this->resolveCsvPath($csvStoragePath);
        $outputDirectory = Storage::disk('local')->path(sprintf('jobs/%s/processed', $jobId));

        if (!is_dir($outputDirectory) && !mkdir($outputDirectory, 0777, true) && !is_dir($outputDirectory)) {
            throw new RuntimeException(sprintf('No se pudo crear el directorio de salida para el job %s.', $jobId));
        }

        $correctionsByInvoice = $this->parseConsolidado($csvInputPath);
        $logger(sprintf('[PREVI] Facturas con observaciones en Consolidado: %d.', count($correctionsByInvoice)));

        $outputZipPath = sprintf('%s/FURIPS_PREVI_corregido_%s.zip', $outputDirectory, $jobId);
        $reportPath = sprintf('%s/reporte_previ_%s.csv', $outputDirectory, $jobId);

        $inputZip = new ZipArchive();
        if ($inputZip->open($zipInputPath) !== true) {
            throw new RuntimeException('No se pudo abrir el ZIP de FURIPS.');
        }

        $outputZip = new ZipArchive();
        if ($outputZip->open($outputZipPath, ZipArchive::CREATE | ZipArchive::OVERWRITE) !== true) {
            $inputZip->close();
            throw new RuntimeException('No se pudo crear el ZIP corregido de salida.');
        }

        $zipContext = $this->buildZipContext($inputZip);
        $pdfTextByInvoice = $this->buildPdfTextByInvoice($invoiceFiles, array_keys($correctionsByInvoice), $logger);
        $correctionsByInvoice = $this->resolveIntelligentCorrections(
            $correctionsByInvoice,
            $zipContext['furips1'],
            $zipContext['furips2'],
            $pdfTextByInvoice,
            $logger,
        );

        $reportRows = [];
        $facturasEnZip = [];
        $facturasCorregidas = [];
        $motivosCorregidos = 0;
        $motivosOmitidos = 0;

        for ($index = 0; $index < $inputZip->numFiles; $index++) {
            $entryName = (string) $inputZip->getNameIndex($index);
            if ($entryName === '') {
                continue;
            }

            if (str_ends_with($entryName, '/')) {
                $outputZip->addEmptyDir(rtrim($entryName, '/'));
                continue;
            }

            $content = $inputZip->getFromIndex($index);
            if ($content === false) {
                continue;
            }

            if (!preg_match('/(^|\/)([^\/]+)_FURIPS(1|2)\.txt$/i', $entryName, $matches)) {
                $outputZip->addFromString($entryName, $content);
                continue;
            }

            $invoice = strtoupper($matches[2]);
            $plane = $matches[3];
            $facturasEnZip[$invoice] = true;

            $invoiceCorrections = $correctionsByInvoice[$invoice] ?? [];
            if ($invoiceCorrections === []) {
                $outputZip->addFromString($entryName, $content);
                continue;
            }

            $rows = $this->parser->parseContents($content, $plane === '1' ? self::FURIPS1_COLUMN_COUNT : self::FURIPS2_COLUMN_COUNT);
            if ($rows === null) {
                $outputZip->addFromString($entryName, $content);
                $reportRows[] = [$invoice, $entryName, 'PARSE_ERROR', 'omitido', sprintf('No fue posible parsear FURIPS%s para aplicar correcciones.', $plane)];
                $motivosOmitidos += count($invoiceCorrections);
                continue;
            }

            foreach ($invoiceCorrections as $correction) {
                $applied = $this->applyCorrection($rows, $invoice, $plane, $correction);
                $status = $applied ? 'corregido' : 'omitido';
                $note = $applied ? ($correction['action_message'] ?? 'Correccion aplicada.') : ($correction['skip_message'] ?? 'Sin informacion suficiente para corregir automaticamente.');
                $reportRows[] = [$invoice, $entryName, $correction['message'], $status, $note];
                if ($applied) {
                    $facturasCorregidas[$invoice] = true;
                    $motivosCorregidos++;
                    $logger(sprintf('[PREVI] %s: %s', $invoice, $correction['action_message'] ?? 'Correccion aplicada.'));
                } else {
                    $motivosOmitidos++;
                    $logger(sprintf('[PREVI] %s: motivo omitido (%s).', $invoice, $correction['rule']));
                }
            }

            $outputZip->addFromString($entryName, $this->parser->render($rows));
        }

        foreach ($correctionsByInvoice as $invoice => $invoiceCorrections) {
            if (isset($facturasEnZip[$invoice])) {
                continue;
            }

            foreach ($invoiceCorrections as $correction) {
                $reportRows[] = [
                    $invoice,
                    '-',
                    $correction['message'],
                    'omitido',
                    'La factura no venia dentro del ZIP cargado para Furips Previ.',
                ];
                $motivosOmitidos++;
                $logger(sprintf('[PREVI] %s: motivo omitido porque la factura no esta en el ZIP.', $invoice));
            }
        }

        $inputZip->close();
        $outputZip->close();

        $this->writeReport($reportPath, $reportRows);
        $durationSeconds = microtime(true) - $startedAt;

        return [
            'zip_corregido' => $this->relativeStoragePath($outputZipPath),
            'reporte_previ' => $this->relativeStoragePath($reportPath),
            'facturas_en_zip' => count($facturasEnZip),
            'facturas_con_glosa_en_csv' => count($correctionsByInvoice),
            'facturas_corregidas' => count($facturasCorregidas),
            'motivos_corregidos' => $motivosCorregidos,
            'motivos_omitidos' => $motivosOmitidos,
            'duracion_humana' => $this->humanDuration($durationSeconds),
            'fuente_consolidado' => $csvStoragePath !== null ? 'upload' : 'workspace',
            'motivos_soportados' => [
                'Codigo CUPS del procedimiento quirurgico principal (40) fuera de tabla: se vacia el campo 40 de FURIPS1.',
                'Se presto servicio UCI (42) vacio o no permitido: se fuerza 0 en el campo 42 de FURIPS1.',
                'Numero de registro del medico (96) vacio o no permitido: se consulta Fox y se usa numr_mprof o, si esta vacio, numd_mprof.',
                'Otros motivos: se intenta inferencia segura con OpenAI usando esquemas FURIPS, el motivo del Consolidado y texto PDF si existe.',
            ],
        ];
    }

    private function resolveCsvPath(?string $csvStoragePath): string
    {
        if (is_string($csvStoragePath) && $csvStoragePath !== '') {
            return Storage::disk('local')->path($csvStoragePath);
        }

        $defaultPath = base_path('Consolidado.csv');
        if (is_file($defaultPath)) {
            return $defaultPath;
        }

        throw new RuntimeException('No se encontro Consolidado.csv. Debes subirlo o dejarlo en la raiz del proyecto.');
    }

    /**
     * @return array<string, array<int, array<string, string>>>
     */
    private function parseConsolidado(string $csvPath): array
    {
        $handle = fopen($csvPath, 'r');
        if ($handle === false) {
            throw new RuntimeException('No se pudo abrir Consolidado.csv.');
        }

        $header = fgetcsv($handle, 0, ';');
        if (!is_array($header)) {
            fclose($handle);
            throw new RuntimeException('Consolidado.csv no tiene encabezado valido.');
        }

        $headerMap = [];
        foreach ($header as $index => $column) {
            $headerMap[trim((string) $column)] = $index;
        }

        $invoiceIndex = $headerMap['NumeroFactura'] ?? null;
        $detailIndex = $headerMap['DetalleValidacion'] ?? null;
        $validationIndex = $headerMap['Validacion'] ?? null;
        if (!is_int($invoiceIndex) || !is_int($detailIndex)) {
            fclose($handle);
            throw new RuntimeException('Consolidado.csv no contiene las columnas NumeroFactura y DetalleValidacion.');
        }

        $grouped = [];

        while (($row = fgetcsv($handle, 0, ';')) !== false) {
            $invoice = strtoupper(trim((string) ($row[$invoiceIndex] ?? '')));
            $detail = trim((string) ($row[$detailIndex] ?? ''));
            $validation = strtoupper(trim((string) ($row[$validationIndex] ?? '')));
            if ($invoice === '' || $detail === '') {
                continue;
            }

            if ($validation === 'FACTURA RECIBIDA EXITOSAMENTE') {
                continue;
            }

            $grouped[$invoice][] = $this->buildCorrection($detail);
        }

        fclose($handle);

        return $grouped;
    }

    /**
     * @return array<string, string>
     */
    private function buildCorrection(string $detail): array
    {
        $normalized = mb_strtolower($detail);
        if (str_contains($normalized, 'codigo cups del procedimiento quirurgico principal') || str_contains($normalized, 'código cups del procedimiento quirúrgico principal')) {
            preg_match('/\[(?<code>[^\]]+)\],\s*no se encuentra dentro de la tabla de referencia CUPS/i', $detail, $matches);

            return [
                'rule' => 'cups_principal_invalido',
                'message' => $detail,
                'reference' => trim((string) ($matches['code'] ?? '')),
                'action_message' => 'Se vacio el campo 40 (CUPS quirurgico principal) en FURIPS1.',
                'skip_message' => 'No se encontro un CUPS principal coincidente para vaciar automaticamente.',
            ];
        }

        if (str_contains($normalized, 'se prest') && str_contains($normalized, 'servicio uci (42)')) {
            return [
                'rule' => 'uci_vacio',
                'message' => $detail,
                'reference' => '',
                'action_message' => 'Se forzo 0 en el campo 42 (servicio UCI) de FURIPS1.',
                'skip_message' => 'No fue necesario ajustar el campo 42 de FURIPS1.',
            ];
        }

        if (str_contains($normalized, 'numero de registro del medico (96)') || str_contains($normalized, 'número de registro del médico (96)')) {
            return [
                'rule' => 'registro_medico_fox',
                'message' => $detail,
                'reference' => '',
                'action_message' => 'Se completo el campo 96 (numero de registro del medico) desde FoxPro.',
                'skip_message' => 'No fue posible completar el campo 96 desde FoxPro.',
            ];
        }

        return [
            'rule' => 'ai_inference',
            'message' => $detail,
            'reference' => '',
            'action_message' => '',
            'skip_message' => 'No fue posible inferir una correccion automatica segura para este motivo.',
        ];
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<string, string> $correction
     */
    private function applyCorrection(array &$rows, string $invoice, string $plane, array $correction): bool
    {
        return match ($correction['rule']) {
            'cups_principal_invalido' => $plane === '1' ? $this->clearMainCups($rows, $invoice, $correction['reference']) : false,
            'uci_vacio' => $plane === '1' ? $this->setUciZero($rows, $invoice) : false,
            'registro_medico_fox' => $plane === '1' ? $this->setMedicalRegistryFromFox($rows, $invoice) : false,
            'ai_resolved' => $this->applyResolvedAiCorrection($rows, $invoice, $plane, $correction),
            default => false,
        };
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<string, string> $correction
     */
    private function applyResolvedAiCorrection(array &$rows, string $invoice, string $plane, array $correction): bool
    {
        if (($correction['target_plane'] ?? '') !== sprintf('FURIPS%s', $plane)) {
            return false;
        }

        $fieldIndex = (int) ($correction['field_index'] ?? -1);
        if ($fieldIndex < 0) {
            return false;
        }

        return $plane === '1'
            ? $this->applyResolvedFurips1Correction($rows, $invoice, $fieldIndex, (string) ($correction['replacement_value'] ?? ''))
            : $this->applyResolvedFurips2Correction($rows, $invoice, $fieldIndex, (string) ($correction['replacement_value'] ?? ''), $correction);
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function applyResolvedFurips1Correction(array &$rows, string $invoice, int $fieldIndex, string $replacementValue): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if (($row[$fieldIndex] ?? '') === $replacementValue) {
                continue;
            }

            $row[$fieldIndex] = $replacementValue;
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<string, string> $correction
     */
    private function applyResolvedFurips2Correction(array &$rows, string $invoice, int $fieldIndex, string $replacementValue, array $correction): bool
    {
        $matchingIndexes = [];

        foreach ($rows as $rowIndex => $row) {
            if (strtoupper(trim($row[0] ?? '')) !== $invoice) {
                continue;
            }

            if (!$this->matchesFurips2Selector($row, $correction)) {
                continue;
            }

            $matchingIndexes[] = $rowIndex;
        }

        if ($matchingIndexes === []) {
            return false;
        }

        if ($this->selectorIsEmpty($correction) && count($matchingIndexes) > 1) {
            return false;
        }

        $applied = false;
        foreach ($matchingIndexes as $rowIndex) {
            if (($rows[$rowIndex][$fieldIndex] ?? '') === $replacementValue) {
                continue;
            }

            $rows[$rowIndex][$fieldIndex] = $replacementValue;
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, string> $row
     * @param array<string, string> $correction
     */
    private function matchesFurips2Selector(array $row, array $correction): bool
    {
        $consecutivo = trim((string) ($correction['f2_consecutivo'] ?? ''));
        if ($consecutivo !== '' && trim((string) ($row[1] ?? '')) !== $consecutivo) {
            return false;
        }

        $codigo = trim((string) ($correction['f2_codigo_servicio'] ?? ''));
        if ($codigo !== '' && trim((string) ($row[3] ?? '')) !== $codigo) {
            return false;
        }

        $descripcionContains = trim((string) ($correction['f2_descripcion_contains'] ?? ''));
        if ($descripcionContains !== '' && !str_contains(mb_strtoupper(trim((string) ($row[4] ?? ''))), mb_strtoupper($descripcionContains))) {
            return false;
        }

        return true;
    }

    /**
     * @param array<string, string> $correction
     */
    private function selectorIsEmpty(array $correction): bool
    {
        return trim((string) ($correction['f2_consecutivo'] ?? '')) === ''
            && trim((string) ($correction['f2_codigo_servicio'] ?? '')) === ''
            && trim((string) ($correction['f2_descripcion_contains'] ?? '')) === '';
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function clearMainCups(array &$rows, string $invoice, string $reference): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $currentValue = trim($row[self::CUPS_PRINCIPAL_INDEX] ?? '');
            if ($currentValue === '') {
                continue;
            }

            if ($reference !== '' && strcasecmp($currentValue, $reference) !== 0) {
                continue;
            }

            $row[self::CUPS_PRINCIPAL_INDEX] = '';
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function setUciZero(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if (($row[self::UCI_INDEX] ?? '') === '0') {
                continue;
            }

            $row[self::UCI_INDEX] = '0';
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function setMedicalRegistryFromFox(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if (trim((string) ($row[self::MEDICAL_REGISTRY_INDEX] ?? '')) !== '') {
                continue;
            }

            $pedido = trim((string) ($row[self::PEDIDO_FIELD_INDEX] ?? ''));
            $foxData = $this->resolveMedicalProfessional($invoice, $pedido);
            if ($foxData === null) {
                continue;
            }

            $replacement = trim($foxData['numr_mprof']) !== '' ? trim($foxData['numr_mprof']) : trim($foxData['numd_mprof']);
            if ($replacement === '') {
                continue;
            }

            $row[self::MEDICAL_REGISTRY_INDEX] = $replacement;
            $applied = true;
        }

        return $applied;
    }

    /**
     * @return array{pedido: string, numd_mprof: string, numr_mprof: string}|null
     */
    private function resolveMedicalProfessional(string $invoice, string $pedido): ?array
    {
        $cacheKey = strtoupper($invoice) . '|' . $pedido;
        if (array_key_exists($cacheKey, $this->medicalLookupCache)) {
            return $this->medicalLookupCache[$cacheKey];
        }

        return $this->medicalLookupCache[$cacheKey] = $this->medicalProfessionalLookup->findByInvoice($invoice, $pedido !== '' ? $pedido : null);
    }

    /**
     * @return array{furips1: array<string, array<int, array<int, string>>>, furips2: array<string, array<int, array<int, string>>>}
     */
    private function buildZipContext(ZipArchive $inputZip): array
    {
        $furips1 = [];
        $furips2 = [];

        for ($index = 0; $index < $inputZip->numFiles; $index++) {
            $entryName = (string) $inputZip->getNameIndex($index);
            if ($entryName === '' || str_ends_with($entryName, '/')) {
                continue;
            }

            if (!preg_match('/(^|\/)([^\/]+)_FURIPS(1|2)\.txt$/i', $entryName, $matches)) {
                continue;
            }

            $invoice = strtoupper($matches[2]);
            $plane = $matches[3];
            $content = $inputZip->getFromIndex($index);
            if ($content === false) {
                continue;
            }

            $rows = $this->parser->parseContents($content, $plane === '1' ? self::FURIPS1_COLUMN_COUNT : self::FURIPS2_COLUMN_COUNT);
            if ($rows === null) {
                continue;
            }

            if ($plane === '1') {
                $furips1[$invoice] = $rows;
                continue;
            }

            $furips2[$invoice] = $rows;
        }

        return ['furips1' => $furips1, 'furips2' => $furips2];
    }

    /**
     * @param array<int, string> $invoiceFiles
     * @param array<int, string> $knownInvoices
     * @return array<string, string>
     */
    private function buildPdfTextByInvoice(array $invoiceFiles, array $knownInvoices, callable $logger): array
    {
        $invoiceLookup = array_fill_keys(array_map('strtoupper', $knownInvoices), true);
        $candidatePaths = [];

        foreach ($invoiceFiles as $invoiceFile) {
            $candidatePaths[] = Storage::disk('local')->path($invoiceFile);
        }

        $fixturesDir = base_path('fixtures/pdf');
        if (is_dir($fixturesDir)) {
            $fixturePaths = glob($fixturesDir . DIRECTORY_SEPARATOR . '*.pdf') ?: [];
            foreach ($fixturePaths as $fixturePath) {
                $candidatePaths[] = $fixturePath;
            }
        }

        $pdfTextByInvoice = [];
        foreach (array_values(array_unique($candidatePaths)) as $candidatePath) {
            if (!is_string($candidatePath) || !is_file($candidatePath)) {
                continue;
            }

            $invoice = $this->extractInvoiceFromPdfPath($candidatePath);
            if ($invoice === null || !isset($invoiceLookup[$invoice])) {
                $analysis = $this->pdfSupportTextExtractor->inferInvoice($candidatePath, array_keys($invoiceLookup));
                $invoice = is_string($analysis['invoice'] ?? null) ? strtoupper(trim($analysis['invoice'])) : null;
            }

            if ($invoice === null || isset($pdfTextByInvoice[$invoice]) || !isset($invoiceLookup[$invoice])) {
                continue;
            }

            $text = trim($this->pdfSupportTextExtractor->extractText($candidatePath));
            if ($text === '') {
                continue;
            }

            $pdfTextByInvoice[$invoice] = $text;
            $logger(sprintf('[PREVI] PDF de soporte asociado a %s para inferencia automatica.', $invoice));
        }

        return $pdfTextByInvoice;
    }

    /**
     * @param array<string, array<int, array<string, string>>> $correctionsByInvoice
     * @param array<string, array<int, array<int, string>>> $furips1ByInvoice
     * @param array<string, array<int, array<int, string>>> $furips2ByInvoice
     * @param array<string, string> $pdfTextByInvoice
     * @return array<string, array<int, array<string, string>>>
     */
    private function resolveIntelligentCorrections(
        array $correctionsByInvoice,
        array $furips1ByInvoice,
        array $furips2ByInvoice,
        array $pdfTextByInvoice,
        callable $logger,
    ): array {
        foreach ($correctionsByInvoice as $invoice => $invoiceCorrections) {
            foreach ($invoiceCorrections as $index => $correction) {
                if (($correction['rule'] ?? '') !== 'ai_inference') {
                    continue;
                }

                $suggestion = $this->intelligentAdvisor->suggest(
                    invoice: $invoice,
                    detail: $correction['message'],
                    furips1Rows: $furips1ByInvoice[$invoice] ?? [],
                    furips2Rows: $furips2ByInvoice[$invoice] ?? [],
                    pdfText: $pdfTextByInvoice[$invoice] ?? null,
                );

                if ($suggestion === null) {
                    $correctionsByInvoice[$invoice][$index]['skip_message'] = 'OpenAI no encontro una correccion segura para este motivo con la evidencia disponible.';
                    continue;
                }

                $correctionsByInvoice[$invoice][$index] = array_merge($correction, [
                    'rule' => 'ai_resolved',
                    'target_plane' => (string) $suggestion['target_plane'],
                    'field_index' => (string) $suggestion['field_index'],
                    'replacement_value' => (string) $suggestion['replacement_value'],
                    'action_message' => trim((string) ($suggestion['action_message'] ?? 'Correccion inferida con OpenAI.')),
                    'skip_message' => trim((string) ($suggestion['reason'] ?? 'La sugerencia AI no pudo aplicarse sobre el plano cargado.')),
                    'f2_consecutivo' => trim((string) ($suggestion['f2_consecutivo'] ?? '')),
                    'f2_codigo_servicio' => trim((string) ($suggestion['f2_codigo_servicio'] ?? '')),
                    'f2_descripcion_contains' => trim((string) ($suggestion['f2_descripcion_contains'] ?? '')),
                ]);
                $logger(sprintf('[PREVI] %s: motivo delegado a inferencia OpenAI (%s).', $invoice, $correctionsByInvoice[$invoice][$index]['target_plane']));
            }
        }

        return $correctionsByInvoice;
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
     * @param array<int, array<int, string>> $rows
     */
    private function writeReport(string $path, array $rows): void
    {
        $handle = fopen($path, 'w');
        if ($handle === false) {
            throw new RuntimeException('No se pudo escribir el reporte de Furips Previ.');
        }

        fputcsv($handle, ['factura', 'archivo', 'motivo', 'estado', 'observacion'], ';');
        foreach ($rows as $row) {
            fputcsv($handle, $row, ';');
        }

        fclose($handle);
    }

    private function relativeStoragePath(string $absolutePath): string
    {
        $prefix = Storage::disk('local')->path('');
        if (str_starts_with($absolutePath, $prefix)) {
            return ltrim(str_replace('\\', '/', substr($absolutePath, strlen($prefix))), '/');
        }

        return $absolutePath;
    }

    private function humanDuration(float $seconds): string
    {
        if ($seconds < 1) {
            return number_format($seconds, 2, '.', '') . ' s';
        }

        if ($seconds < 60) {
            return number_format($seconds, 1, '.', '') . ' s';
        }

        $minutes = floor($seconds / 60);
        $remaining = (int) round($seconds % 60);

        return sprintf('%d min %02d s', (int) $minutes, $remaining);
    }
}