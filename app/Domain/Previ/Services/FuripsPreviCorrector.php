<?php

declare(strict_types=1);

namespace App\Domain\Previ\Services;

use App\Domain\Furips\Services\FuripsCsvParser;
use Illuminate\Support\Facades\Storage;
use RuntimeException;
use ZipArchive;

final class FuripsPreviCorrector
{
    private const FURIPS1_COLUMN_COUNT = 102;
    private const FACTURA_FIELD_INDEX = 2;
    private const CUPS_PRINCIPAL_INDEX = 39;
    private const UCI_INDEX = 41;

    public function __construct(
        private readonly FuripsCsvParser $parser,
    ) {
    }

    /**
     * @param callable(string, string=): void $logger
     * @return array<string, mixed>
     */
    public function handle(string $jobId, string $zipStoragePath, ?string $csvStoragePath, callable $logger): array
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

            if ($plane !== '1') {
                $outputZip->addFromString($entryName, $content);
                continue;
            }

            $invoiceCorrections = $correctionsByInvoice[$invoice] ?? [];
            if ($invoiceCorrections === []) {
                $outputZip->addFromString($entryName, $content);
                continue;
            }

            $rows = $this->parser->parseContents($content, self::FURIPS1_COLUMN_COUNT);
            if ($rows === null) {
                $outputZip->addFromString($entryName, $content);
                $reportRows[] = [$invoice, $entryName, 'PARSE_ERROR', 'omitido', 'No fue posible parsear FURIPS1 para aplicar correcciones.'];
                $motivosOmitidos += count($invoiceCorrections);
                continue;
            }

            foreach ($invoiceCorrections as $correction) {
                $applied = $this->applyCorrection($rows, $invoice, $correction);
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

        return [
            'rule' => 'omitido',
            'message' => $detail,
            'reference' => '',
            'action_message' => '',
            'skip_message' => 'Motivo no soportado automaticamente en esta primera version de Furips Previ.',
        ];
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<string, string> $correction
     */
    private function applyCorrection(array &$rows, string $invoice, array $correction): bool
    {
        return match ($correction['rule']) {
            'cups_principal_invalido' => $this->clearMainCups($rows, $invoice, $correction['reference']),
            'uci_vacio' => $this->setUciZero($rows, $invoice),
            default => false,
        };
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