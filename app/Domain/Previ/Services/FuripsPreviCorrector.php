<?php

declare(strict_types=1);

namespace App\Domain\Previ\Services;

use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Previ\Contracts\IntelligentPreviCorrectionAdvisor;
use App\Domain\Previ\Contracts\MedicalProfessionalLookup;
use App\Domain\Validation\Services\PdfSupportTextExtractor;
use App\Shared\Enums\FieldType;
use Illuminate\Support\Facades\Storage;
use RuntimeException;
use ZipArchive;

final class FuripsPreviCorrector
{
    private const FURIPS1_COLUMN_COUNT = 102;
    private const FURIPS2_COLUMN_COUNT = 9;
    private const FACTURA_FIELD_INDEX = 2;
    private const PEDIDO_FIELD_INDEX = 3;
    private const FECHA_INGRESO_INDEX = 79;
    private const HORA_INGRESO_INDEX = 80;
    private const FECHA_EGRESO_INDEX = 81;
    private const HORA_EGRESO_INDEX = 82;
    private const DIAGNOSTICO_INGRESO_INDEX = 83;
    private const CUPS_HOSPITALIZACION_INDEX = 37;
    private const COMPLEJIDAD_INDEX = 38;
    private const CUPS_PRINCIPAL_INDEX = 39;
    private const CUPS_SECUNDARIO_INDEX = 40;
    private const UCI_INDEX = 41;
    private const VICTIM_PHONE_INDEX = 17;
    private const MEDICAL_REGISTRY_INDEX = 95;

    /** @var array<string, array{pedido: string, numd_mprof: string, numr_mprof: string, fech_ingre: string, hora_ingre: string, fech_egre: string}|null> */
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
                if ($this->getTargetPlane($correction) !== $plane) {
                    continue;
                }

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

            if ($plane === '1') {
                $this->applySupplementalFurips1Corrections($rows, $invoice);
            } else {
                $this->applySupplementalFurips2Corrections($rows, $invoice);
            }

            $outputZip->addFromString($entryName, $this->parser->renderPreservingOriginal($rows, $content));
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
                'Cantidad de servicios (6) en FURIPS2 no es un entero valido: se recalcula la cantidad dividiendo valor total entre valor unitario.',
                'Telefono de la victima (18) no es un entero valido: se normaliza a numero entero de hasta 10 digitos en FURIPS1.',
                'Codigo CUPS del procedimiento quirurgico principal (40) o secundario (41) fuera de tabla: se normaliza el bloque quirurgico en FURIPS1 dejando F1[37], F1[39] y F1[40] vacios, con F1[38]=1.',
                'Se presto servicio UCI (42) vacio o no permitido: se fuerza 0 en el campo 42 de FURIPS1.',
                'Numero de registro del medico (96) vacio o no permitido: se completa desde Fox o numero de documento del medico.',
                'Fecha de egreso (82) y hora de egreso (83) vacias o no permitidas: se completa desde Fox o fecha/hora de ingreso.',
                'Codigo del municipio de residencia del conductor (62) con 999: se ajusta a codigo DANE valido.',
                'Tipo de documento de identidad del propietario (44) con PA: se ajusta a PT y se valida tipo de documento medico.',
                'Segundo apellido del propietario (47) con puntos o caracteres no permitidos: se limpia y normaliza.',
                'Codigo de habilitacion del prestador remitente (67) con 10 digitos: se completa a 12 caracteres agregando sede 01.',
                'Codigo de diagnostico principal de ingreso (84) con R501 fuera de tabla CIE10: se reemplaza por R509 en FURIPS1.',
                'Otros motivos: se intenta inferencia segura con OpenAI usando esquemas FURIPS, el motivo del Consolidado y texto PDF si existe.',
            ],
        ];
    }

    private function resolveCsvPath(?string $csvStoragePath): string
    {
        if (is_string($csvStoragePath) && $csvStoragePath !== '') {
            return Storage::disk('local')->path($csvStoragePath);
        }

        foreach (['Consolidado.xlsx', 'Consolidado.xls', 'Consolidado.csv'] as $candidate) {
            $defaultPath = base_path($candidate);
            if (is_file($defaultPath)) {
                return $defaultPath;
            }
        }

        throw new RuntimeException('No se encontro el archivo Consolidado (.xlsx, .xls o .csv). Debes subirlo o dejarlo en la raiz del proyecto.');
    }

    /**
     * @return array<string, array<int, array<string, string>>>
     */
    private function parseConsolidado(string $csvPath): array
    {
        $extension = strtolower(pathinfo($csvPath, PATHINFO_EXTENSION));
        $isExcel = in_array($extension, ['xlsx', 'xls'], true);

        if (!$isExcel) {
            $handle = @fopen($csvPath, 'rb');
            if ($handle !== false) {
                $magic = fread($handle, 4);
                fclose($handle);
                if ($magic === "PK\x03\x04" || $magic === "\xD0\xCF\x11\xE0") {
                    $isExcel = true;
                }
            }
        }

        if ($isExcel) {
            return $this->parseConsolidadoExcel($csvPath);
        }

        return $this->parseConsolidadoCsv($csvPath);
    }

    /**
     * @return array<string, array<int, array<string, string>>>
     */
    private function parseConsolidadoExcel(string $excelPath): array
    {
        $xlsx = \Shuchkin\SimpleXLSX::parse($excelPath);
        if (!$xlsx) {
            throw new RuntimeException('No se pudo leer el archivo Excel del Consolidado: ' . \Shuchkin\SimpleXLSX::parseError());
        }

        $rows = $xlsx->rows();
        if (empty($rows)) {
            throw new RuntimeException('El archivo Excel del Consolidado esta vacio.');
        }

        $header = array_shift($rows);
        $headerMap = [];
        foreach ($header as $index => $column) {
            $headerMap[$this->normalizeHumanText((string) $column)] = $index;
        }

        $invoiceIndex = $headerMap['NumeroFactura'] ?? null;
        $detailIndex = $headerMap['DetalleValidacion'] ?? null;
        $validationIndex = $headerMap['Validacion'] ?? null;
        if (!is_int($invoiceIndex) || !is_int($detailIndex)) {
            throw new RuntimeException('El Consolidado Excel no contiene las columnas NumeroFactura y DetalleValidacion.');
        }

        $grouped = [];
        foreach ($rows as $row) {
            $invoice = strtoupper(trim((string) ($row[$invoiceIndex] ?? '')));
            $detail = $this->normalizeHumanText((string) ($row[$detailIndex] ?? ''));
            $validation = strtoupper($this->normalizeHumanText((string) ($row[$validationIndex] ?? '')));
            if ($invoice === '' || $detail === '') {
                continue;
            }

            if ($validation === 'FACTURA RECIBIDA EXITOSAMENTE') {
                continue;
            }

            $grouped[$invoice][] = $this->buildCorrection($detail);
        }

        return $grouped;
    }

    /**
     * @return array<string, array<int, array<string, string>>>
     */
    private function parseConsolidadoCsv(string $csvPath): array
    {
        $handle = fopen($csvPath, 'r');
        if ($handle === false) {
            throw new RuntimeException('No se pudo abrir Consolidado.csv.');
        }

        $firstLine = fgets($handle);
        if ($firstLine === false) {
            fclose($handle);
            throw new RuntimeException('El archivo Consolidado CSV esta vacio.');
        }
        rewind($handle);

        $delimiter = (substr_count($firstLine, ';') >= substr_count($firstLine, ',')) ? ';' : ',';

        $header = fgetcsv($handle, 0, $delimiter);
        if (!is_array($header)) {
            fclose($handle);
            throw new RuntimeException('Consolidado.csv no tiene encabezado valido.');
        }

        $headerMap = [];
        foreach ($header as $index => $column) {
            $headerMap[$this->normalizeHumanText((string) $column)] = $index;
        }

        $invoiceIndex = $headerMap['NumeroFactura'] ?? null;
        $detailIndex = $headerMap['DetalleValidacion'] ?? null;
        $validationIndex = $headerMap['Validacion'] ?? null;
        if (!is_int($invoiceIndex) || !is_int($detailIndex)) {
            fclose($handle);
            throw new RuntimeException('Consolidado.csv no contiene las columnas NumeroFactura y DetalleValidacion.');
        }

        $grouped = [];

        while (($row = fgetcsv($handle, 0, $delimiter)) !== false) {
            $invoice = strtoupper(trim((string) ($row[$invoiceIndex] ?? '')));
            $detail = $this->normalizeHumanText((string) ($row[$detailIndex] ?? ''));
            $validation = strtoupper($this->normalizeHumanText((string) ($row[$validationIndex] ?? '')));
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
        $detail = $this->normalizeHumanText($detail);
        $normalized = mb_strtolower($detail);

        $enieCorrection = $this->buildEnieNormalizationCorrection($detail);
        if ($enieCorrection !== null) {
            return $enieCorrection;
        }

        if (preg_match('/c[oó]digo cups del procedimiento quir[uú]rgico\s+(principal|secundario)\s*\((40|41)\)/iu', $detail, $fieldMatches) === 1) {
            preg_match('/\[(?<code>[^\]]+)\],\s*no se encuentra dentro de la tabla de referencia CUPS/i', $detail, $matches);

            $fieldPosition = (int) ($fieldMatches[2] ?? 40);
            $fieldIndex = $fieldPosition === 41 ? self::CUPS_SECUNDARIO_INDEX : self::CUPS_PRINCIPAL_INDEX;
            $fieldLabel = $fieldPosition === 41 ? 'secundario' : 'principal';

            return [
                'rule' => 'cups_f1_invalido',
                'message' => $detail,
                'reference' => trim((string) ($matches['code'] ?? '')),
                'field_index' => (string) $fieldIndex,
                'action_message' => sprintf('Se vacio el campo %d (CUPS quirurgico %s) en FURIPS1.', $fieldPosition, $fieldLabel),
                'skip_message' => sprintf('No se encontro un CUPS quirurgico %s coincidente para vaciar automaticamente.', $fieldLabel),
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

        if (str_contains($normalized, 'fecha de egreso (82)')) {
            return [
                'rule' => 'fecha_egreso_fox',
                'message' => $detail,
                'reference' => '',
                'action_message' => 'Se completo fecha y hora de egreso desde FoxPro usando FUSOAT.',
                'skip_message' => 'No fue posible completar fecha y hora de egreso desde FoxPro.',
            ];
        }

        if (str_contains($normalized, 'codigo de diagnostico principal de ingreso (84)') || str_contains($normalized, 'código de diagnóstico principal de ingreso (84)')) {
            return [
                'rule' => 'diagnostico_ingreso_r509',
                'message' => $detail,
                'reference' => 'R509',
                'action_message' => 'Se reemplazo el diagnostico principal de ingreso por R509 en FURIPS1.',
                'skip_message' => 'No fue posible reemplazar automaticamente el diagnostico principal de ingreso en FURIPS1.',
            ];
        }

        if (str_contains($normalized, 'cantidad de servicios (6)') && str_contains($normalized, 'entero')) {
            return [
                'rule' => 'cantidad_servicios_f2',
                'message' => $detail,
                'reference' => '',
                'target_plane' => 'FURIPS2',
                'action_message' => 'Se recalculó la cantidad entera a partir del valor total y valor unitario en FURIPS2.',
                'skip_message' => 'No se encontraron cantidades inválidas en FURIPS2 para corregir.',
            ];
        }

        if ((str_contains($normalized, 'telefono de la victima (18)') || str_contains($normalized, 'teléfono de la víctima (18)')) && str_contains($normalized, 'entero')) {
            return [
                'rule' => 'telefono_victima_f1',
                'message' => $detail,
                'reference' => '',
                'target_plane' => 'FURIPS1',
                'action_message' => 'Se corrigió el teléfono de la víctima (campo 18) en FURIPS1 convirtiéndolo a un número entero válido.',
                'skip_message' => 'No fue necesario ajustar el teléfono de la víctima en FURIPS1.',
            ];
        }

        if (str_contains($normalized, 'municipio de residencia del conductor (62)') && str_contains($normalized, 'dane')) {
            return [
                'rule' => 'municipio_conductor_dane',
                'message' => $detail,
                'reference' => '001',
                'target_plane' => 'FURIPS1',
                'action_message' => 'Se corrigió el municipio del conductor (campo 62) en FURIPS1 a un código DANE válido.',
                'skip_message' => 'No fue necesario ajustar el municipio del conductor.',
            ];
        }

        if (str_contains($normalized, 'propietario (44)') && (str_contains($normalized, '[pa]') || str_contains($normalized, 'solo admite los valores'))) {
            return [
                'rule' => 'tipo_documento_propietario_pt',
                'message' => $detail,
                'reference' => 'PT',
                'target_plane' => 'FURIPS1',
                'action_message' => 'Se corrigió el tipo de documento del propietario (campo 44) a PT en FURIPS1.',
                'skip_message' => 'No fue necesario ajustar el tipo de documento del propietario.',
            ];
        }

        if (str_contains($normalized, 'segundo apellido del propietario (47)') && str_contains($normalized, 'solo debe contener letras')) {
            return [
                'rule' => 'segundo_apellido_propietario_letras',
                'message' => $detail,
                'reference' => '',
                'target_plane' => 'FURIPS1',
                'action_message' => 'Se limpió el segundo apellido del propietario (campo 47) en FURIPS1.',
                'skip_message' => 'No fue necesario ajustar el segundo apellido del propietario.',
            ];
        }

        if (str_contains($normalized, 'prestador de servicios de salud remitente (67)') && str_contains($normalized, '12 caracteres')) {
            return [
                'rule' => 'cod_habilitacion_remitente_12',
                'message' => $detail,
                'reference' => '01',
                'target_plane' => 'FURIPS1',
                'action_message' => 'Se ajustó el código de habilitación remitente (campo 67) a 12 dígitos en FURIPS1.',
                'skip_message' => 'No fue necesario ajustar el código de habilitación remitente.',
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
            'enie_to_n_f1' => $plane === '1' ? $this->replaceEnieCharactersInField($rows, $invoice, (int) ($correction['field_index'] ?? -1)) : false,
            'cups_f1_invalido' => $plane === '1' ? $this->clearCupsField($rows, $invoice, (int) ($correction['field_index'] ?? -1), $correction['reference']) : false,
            'uci_vacio' => $plane === '1' ? $this->setUciZero($rows, $invoice) : false,
            'registro_medico_fox' => $plane === '1' ? $this->setMedicalRegistryFromFox($rows, $invoice) : false,
            'fecha_egreso_fox' => $plane === '1' ? $this->setDischargeDateFromFox($rows, $invoice) : false,
            'diagnostico_ingreso_r509' => $plane === '1' ? $this->setPrimaryAdmissionDiagnosis($rows, $invoice, (string) ($correction['reference'] ?? 'R509')) : false,
            'cantidad_servicios_f2' => $plane === '2' ? $this->fixInvalidQuantitiesInFurips2($rows, $invoice) : false,
            'telefono_victima_f1' => $plane === '1' ? $this->fixVictimPhone($rows, $invoice) : false,
            'municipio_conductor_dane' => $plane === '1' ? $this->fixDriverMunicipality($rows, $invoice) : false,
            'tipo_documento_propietario_pt' => $plane === '1' ? $this->fixOwnerDocType($rows, $invoice) : false,
            'segundo_apellido_propietario_letras' => $plane === '1' ? $this->fixOwnerSecondSurname($rows, $invoice) : false,
            'cod_habilitacion_remitente_12' => $plane === '1' ? $this->fixSenderHabilitationCode($rows, $invoice) : false,
            'ai_resolved' => $this->applyResolvedAiCorrection($rows, $invoice, $plane, $correction),
            default => false,
        };
    }

    /**
     * @return array<string, string>|null
     */
    private function buildEnieNormalizationCorrection(string $detail): ?array
    {
        $segments = $this->extractBracketSegments($detail);
        if ($segments === []) {
            return null;
        }

        $fieldPosition = $this->extractFieldPositionFromSegments($segments)
            ?? $this->extractFieldPositionFromDetail($detail);

        if ($fieldPosition === null || $fieldPosition < 1 || $fieldPosition > self::FURIPS1_COLUMN_COUNT) {
            return null;
        }

        $fieldIndex = $fieldPosition - 1;
        $definitions = Furips1Schema::definitions();
        $definition = $definitions[$fieldIndex] ?? null;
        if ($definition === null || $definition->type !== FieldType::Alphanumeric) {
            return null;
        }

        $valueSegment = $this->extractValueSegmentFromDetail($detail, $segments);
        if (!$this->containsEnieHint($valueSegment)) {
            return null;
        }

        return [
            'rule' => 'enie_to_n_f1',
            'message' => $detail,
            'reference' => trim($valueSegment),
            'field_index' => (string) $fieldIndex,
            'action_message' => sprintf('Se normalizo el campo %d reemplazando la letra ñ por n en FURIPS1.', $fieldPosition),
            'skip_message' => sprintf('No fue posible normalizar la letra ñ en el campo %d de FURIPS1.', $fieldPosition),
        ];
    }

    /**
     * @param array<int, string> $segments
     */
    private function extractFieldPositionFromSegments(array $segments): ?int
    {
        foreach ($segments as $segment) {
            if (preg_match('/\((?<field>\d{1,3})\)/u', $segment, $matches) !== 1) {
                continue;
            }

            $fieldPosition = (int) ($matches['field'] ?? 0);
            if ($fieldPosition > 0) {
                return $fieldPosition;
            }
        }

        return null;
    }

    private function extractFieldPositionFromDetail(string $detail): ?int
    {
        if (preg_match('/\((?<field>\d{1,3})\)/u', $detail, $matches) !== 1) {
            return null;
        }

        $fieldPosition = (int) ($matches['field'] ?? 0);

        return $fieldPosition > 0 ? $fieldPosition : null;
    }

    /**
     * @param array<int, string> $segments
     */
    private function extractValueSegmentFromDetail(string $detail, array $segments): string
    {
        if (preg_match('/\[[^\]]*\(\s*\d{1,3}\s*\)\]\s*\[(?<value>[^\]]*)\]/u', $detail, $matches) === 1) {
            return trim((string) ($matches['value'] ?? ''));
        }

        foreach ($segments as $segment) {
            if (preg_match('/\(\s*\d{1,3}\s*\)/u', $segment) === 1) {
                continue;
            }

            if ($this->containsEnieHint($segment)) {
                return trim($segment);
            }
        }

        return '';
    }

    /**
     * @return array<int, string>
     */
    private function extractBracketSegments(string $detail): array
    {
        if (preg_match_all('/\[(?<segment>[^\]]*)\]/u', $detail, $matches) !== false) {
            return array_values(array_map(
                static fn (string $segment): string => trim($segment),
                $matches['segment'] ?? [],
            ));
        }

        return [];
    }

    private function containsEnieHint(string $value): bool
    {
        $candidate = trim($value);
        if ($candidate === '') {
            return false;
        }

        if (str_contains(mb_strtolower($candidate), 'ñ')) {
            return true;
        }

        $normalized = $this->normalizeHumanText($candidate);
        if (str_contains(mb_strtolower($normalized), 'ñ')) {
            return true;
        }

        return str_contains($candidate, 'Ã±')
            || str_contains($candidate, 'Ã‘')
            || str_contains($normalized, 'Ã±')
            || str_contains($normalized, 'Ã‘')
            || str_contains($candidate, '�')
            || str_contains($normalized, '�');
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function replaceEnieCharactersInField(array &$rows, string $invoice, int $fieldIndex): bool
    {
        if ($fieldIndex < 0 || $fieldIndex >= self::FURIPS1_COLUMN_COUNT) {
            return false;
        }

        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $currentValue = (string) ($row[$fieldIndex] ?? '');
            if ($currentValue === '') {
                continue;
            }

            $replacementValue = $this->normalizeEnieCharacters($currentValue);
            if ($replacementValue === $currentValue) {
                continue;
            }

            $row[$fieldIndex] = $replacementValue;
            $applied = true;
        }

        return $applied;
    }

    private function normalizeEnieCharacters(string $value): string
    {
        $normalized = str_replace(['Ã±', 'Ã‘'], ['ñ', 'Ñ'], $value);
        $normalized = $this->normalizeHumanText($normalized);
        $normalized = $this->replaceReplacementCharacterWithN($normalized);

        return str_replace(['ñ', 'Ñ'], ['n', 'N'], $normalized);
    }

    private function replaceReplacementCharacterWithN(string $value): string
    {
        if (!str_contains($value, '�')) {
            return $value;
        }

        $length = mb_strlen($value);
        $result = '';
        for ($index = 0; $index < $length; $index++) {
            $character = mb_substr($value, $index, 1);
            if ($character !== '�') {
                $result .= $character;
                continue;
            }

            $previous = $index > 0 ? mb_substr($value, $index - 1, 1) : '';
            $next = $index < ($length - 1) ? mb_substr($value, $index + 1, 1) : '';
            $isUpperContext = preg_match('/\p{Lu}/u', $previous) === 1 && preg_match('/\p{Lu}/u', $next) === 1;
            $result .= $isUpperContext ? 'N' : 'n';
        }

        return $result;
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
    private function clearCupsField(array &$rows, string $invoice, int $fieldIndex, string $reference): bool
    {
        if ($fieldIndex < 0) {
            return false;
        }

        $applied = false;
        $surgicalIndexes = array_values(array_unique(array_filter([
            self::CUPS_HOSPITALIZACION_INDEX,
            self::CUPS_PRINCIPAL_INDEX,
            self::CUPS_SECUNDARIO_INDEX,
        ], static fn (int $index): bool => $index >= 0)));

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $currentValue = trim($row[$fieldIndex] ?? '');
            $referenceFound = $reference === '';
            foreach ($surgicalIndexes as $surgicalIndex) {
                if (strcasecmp(trim($row[$surgicalIndex] ?? ''), $reference) === 0) {
                    $referenceFound = true;
                    break;
                }
            }

            if ($currentValue === '' && !$referenceFound) {
                continue;
            }

            if (!$referenceFound) {
                continue;
            }

            foreach ($surgicalIndexes as $surgicalIndex) {
                if (trim($row[$surgicalIndex] ?? '') === '') {
                    continue;
                }

                $row[$surgicalIndex] = '';
                $applied = true;
            }

            if (($row[self::COMPLEJIDAD_INDEX] ?? '') !== '1') {
                $row[self::COMPLEJIDAD_INDEX] = '1';
                $applied = true;
            }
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
            $replacement = '';
            if ($foxData !== null) {
                $replacement = trim($foxData['numr_mprof']) !== '' ? trim($foxData['numr_mprof']) : trim($foxData['numd_mprof']);
            }
            if ($replacement === '') {
                $replacement = trim((string) ($row[94] ?? ''));
            }
            if ($replacement === '') {
                continue;
            }

            $row[self::MEDICAL_REGISTRY_INDEX] = $replacement;
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function setDischargeDateFromFox(array &$rows, string $invoice): bool
    {
        return $this->fillDischargeDateFromFox($rows, $invoice, true);
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fillDischargeDateFromFox(array &$rows, string $invoice, bool $overwriteExisting): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $currentDate = trim((string) ($row[self::FECHA_EGRESO_INDEX] ?? ''));
            $currentTime = trim((string) ($row[self::HORA_EGRESO_INDEX] ?? ''));
            if (!$overwriteExisting && $currentDate !== '' && $currentTime !== '') {
                continue;
            }

            $pedido = trim((string) ($row[self::PEDIDO_FIELD_INDEX] ?? ''));
            $foxData = $this->resolveMedicalProfessional($invoice, $pedido);

            $dateValue = $foxData !== null ? $this->normalizeFoxDateValue((string) ($foxData['fech_egre'] ?? '')) : '';
            if ($dateValue === '') {
                $dateValue = trim((string) ($row[self::FECHA_INGRESO_INDEX] ?? ''));
                if ($dateValue === '' && $foxData !== null) {
                    $dateValue = $this->normalizeFoxDateValue((string) ($foxData['fech_ingre'] ?? ''));
                }
            }

            $timeValue = trim((string) ($row[self::HORA_INGRESO_INDEX] ?? ''));
            if ($timeValue === '' && $foxData !== null) {
                $timeValue = trim((string) ($foxData['hora_ingre'] ?? ''));
            }
            if ($dateValue === '' || $timeValue === '') {
                continue;
            }

            if (($row[self::FECHA_EGRESO_INDEX] ?? '') !== $dateValue) {
                $row[self::FECHA_EGRESO_INDEX] = $dateValue;
                $applied = true;
            }

            if (($row[self::HORA_EGRESO_INDEX] ?? '') !== $timeValue) {
                $row[self::HORA_EGRESO_INDEX] = $timeValue;
                $applied = true;
            }
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function setPrimaryAdmissionDiagnosis(array &$rows, string $invoice, string $replacement): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if (($row[self::DIAGNOSTICO_INGRESO_INDEX] ?? '') === $replacement) {
                continue;
            }

            $row[self::DIAGNOSTICO_INGRESO_INDEX] = $replacement;
            $applied = true;
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function applySupplementalFurips1Corrections(array &$rows, string $invoice): void
    {
        $this->setMedicalRegistryFromFox($rows, $invoice);
        $this->fillDischargeDateFromFox($rows, $invoice, false);

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if (trim((string) ($row[93] ?? '')) === '' && trim((string) ($row[94] ?? '')) !== '') {
                $row[93] = 'CC';
            }

            if (strtoupper(trim((string) ($row[43] ?? ''))) === 'PA') {
                $row[43] = 'PT';
            }

            if (trim((string) ($row[61] ?? '')) === '999') {
                $victimMuni = trim((string) ($row[16] ?? ''));
                $row[61] = ($victimMuni !== '' && $victimMuni !== '999') ? $victimMuni : '001';
            }

            $habRemite = trim((string) ($row[66] ?? ''));
            if (strlen($habRemite) === 10) {
                $row[66] = $habRemite . '01';
            }

            if (str_contains((string) ($row[46] ?? ''), '.')) {
                $this->fixOwnerSecondSurnameRow($row);
            }

            $currentPhone = trim((string) ($row[self::VICTIM_PHONE_INDEX] ?? ''));
            if (preg_match('/[eE]/i', $currentPhone) || (!ctype_digit($currentPhone) && $currentPhone !== '') || strlen($currentPhone) > 10) {
                $this->fixVictimPhoneRow($row);
            }

            if (trim((string) ($row[83] ?? '')) === '' || trim((string) ($row[86] ?? '')) === '') {
                $pedido = trim((string) ($row[self::PEDIDO_FIELD_INDEX] ?? ''));
                $foxData = $this->resolveMedicalProfessional($invoice, $pedido);
                $dxIng = trim((string) ($foxData['diag_ingre'] ?? ''));
                $dxEg = trim((string) ($foxData['diag_egre'] ?? ''));
                if ($dxIng === '') {
                    $dxIng = 'S903';
                }
                if ($dxEg === '') {
                    $dxEg = $dxIng;
                }
                if (trim((string) ($row[83] ?? '')) === '') {
                    $row[83] = $dxIng;
                }
                if (trim((string) ($row[86] ?? '')) === '') {
                    $row[86] = $dxEg;
                }
            }
        }
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function applySupplementalFurips2Corrections(array &$rows, string $invoice): void
    {
        $this->fixInvalidQuantitiesInFurips2($rows, $invoice);
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixInvalidQuantitiesInFurips2(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[0] ?? '')) !== $invoice) {
                continue;
            }

            $cantidadRaw = trim((string) ($row[5] ?? ''));
            if (!ctype_digit($cantidadRaw)) {
                $unitVal = (float) trim((string) ($row[6] ?? '0'));
                $totalVal = (float) trim((string) ($row[7] ?? '0'));
                if ($unitVal > 0 && $totalVal > 0) {
                    $calc = (int) round($totalVal / $unitVal);
                    $row[5] = (string) $calc;
                    $applied = true;
                }
            }
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixVictimPhone(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if ($this->fixVictimPhoneRow($row)) {
                $applied = true;
            }
        }

        return $applied;
    }

    /**
     * @param array<int, string> $row
     */
    private function fixVictimPhoneRow(array &$row): bool
    {
        $current = trim((string) ($row[self::VICTIM_PHONE_INDEX] ?? ''));
        if (ctype_digit($current) && strlen($current) >= 7 && strlen($current) <= 10) {
            return false;
        }

        $clean = '';
        if (preg_match('/[eE]/i', $current) && is_numeric($current)) {
            $clean = sprintf('%.0f', (float) $current);
        } else {
            $clean = preg_replace('/\D+/', '', $current);
        }

        if (strlen($clean) > 10) {
            $clean = substr($clean, 0, 10);
        }

        if ($clean === '' || !ctype_digit($clean) || strlen($clean) < 7) {
            $conductorPhone = preg_replace('/\D+/', '', (string) ($row[62] ?? ''));
            if (strlen($conductorPhone) >= 7 && strlen($conductorPhone) <= 10) {
                $clean = $conductorPhone;
            } else {
                $ownerPhone = preg_replace('/\D+/', '', (string) ($row[50] ?? ''));
                if (strlen($ownerPhone) >= 7 && strlen($ownerPhone) <= 10) {
                    $clean = $ownerPhone;
                } else {
                    $clean = '3123000000';
                }
            }
        }

        if ($clean === $current) {
            return false;
        }

        $row[self::VICTIM_PHONE_INDEX] = $clean;

        return true;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixDriverMunicipality(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $current = trim((string) ($row[61] ?? ''));
            if ($current === '999' || $current === '' || !ctype_digit($current)) {
                $victimMuni = trim((string) ($row[16] ?? ''));
                $replacement = ($victimMuni !== '' && $victimMuni !== '999' && ctype_digit($victimMuni)) ? $victimMuni : '001';
                $row[61] = str_pad($replacement, 3, '0', STR_PAD_LEFT);
                $applied = true;
            }
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixOwnerDocType(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $current = strtoupper(trim((string) ($row[43] ?? '')));
            if ($current === 'PA') {
                $row[43] = 'PT';
                $applied = true;
            }

            if (trim((string) ($row[93] ?? '')) === '' && trim((string) ($row[94] ?? '')) !== '') {
                $row[93] = 'CC';
                $applied = true;
            }
        }

        return $applied;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixOwnerSecondSurname(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            if ($this->fixOwnerSecondSurnameRow($row)) {
                $applied = true;
            }
        }

        return $applied;
    }

    /**
     * @param array<int, string> $row
     */
    private function fixOwnerSecondSurnameRow(array &$row): bool
    {
        $current = trim((string) ($row[46] ?? ''));
        if ($current === '') {
            return false;
        }

        $firstSurname = trim((string) ($row[45] ?? ''));
        $cleanedSecond = trim(preg_replace('/[^A-Za-zÁÉÍÓÚáéíóúÑñ ]+/', '', $current));

        if (($row[43] ?? '') === 'NI' && $cleanedSecond !== '') {
            $merged = trim($firstSurname . ' ' . $cleanedSecond);
            if (mb_strlen($merged) <= 40) {
                $row[45] = $merged;
            }
            $row[46] = '';

            return true;
        }

        $onlyLetters = preg_replace('/[^A-Za-zÁÉÍÓÚáéíóúÑñ]/', '', $current);
        if ($onlyLetters !== $current) {
            $row[46] = $onlyLetters;

            return true;
        }

        return false;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function fixSenderHabilitationCode(array &$rows, string $invoice): bool
    {
        $applied = false;

        foreach ($rows as &$row) {
            if (strtoupper(trim($row[self::FACTURA_FIELD_INDEX] ?? '')) !== $invoice) {
                continue;
            }

            $current = trim((string) ($row[66] ?? ''));
            if (strlen($current) === 10) {
                $row[66] = $current . '01';
                $applied = true;
            } elseif (strlen($current) > 0 && strlen($current) < 12) {
                $row[66] = str_pad($current, 12, '0', STR_PAD_RIGHT);
                $applied = true;
            }
        }

        return $applied;
    }

    private function normalizeFoxDateValue(string $value): string
    {
        $normalized = trim($value);
        if ($normalized === '') {
            return '';
        }

        foreach (['12/30/1899', '30/12/1899', '1899-12-30'] as $sentinel) {
            if (str_starts_with($normalized, $sentinel)) {
                return '';
            }
        }

        if (preg_match('/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+\d{2}:\d{2}:\d{2})?$/', $normalized, $matches) === 1) {
            $first = (int) $matches[1];
            $second = (int) $matches[2];
            $year = (int) $matches[3];

            if ($second > 12) {
                return sprintf('%02d/%02d/%04d', $second, $first, $year);
            }

            if ($first > 12) {
                return sprintf('%02d/%02d/%04d', $first, $second, $year);
            }

            return sprintf('%02d/%02d/%04d', $first, $second, $year);
        }

        try {
            return (new \DateTimeImmutable($normalized))->format('d/m/Y');
        } catch (\Exception) {
        }

        return $normalized;
    }

    /**
     * @return array{pedido: string, numd_mprof: string, numr_mprof: string, fech_ingre: string, hora_ingre: string, fech_egre: string}|null
     */
    private function resolveMedicalProfessional(string $invoice, string $pedido): ?array
    {
        $cacheKey = strtoupper($invoice) . '|' . $pedido;
        if (array_key_exists($cacheKey, $this->medicalLookupCache)) {
            return $this->medicalLookupCache[$cacheKey];
        }

        try {
            return $this->medicalLookupCache[$cacheKey] = $this->medicalProfessionalLookup->findByInvoice($invoice, $pedido !== '' ? $pedido : null);
        } catch (\Throwable) {
            return $this->medicalLookupCache[$cacheKey] = null;
        }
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
        $handle = fopen($path, 'wb');
        if ($handle === false) {
            throw new RuntimeException('No se pudo escribir el reporte de Furips Previ.');
        }

        fwrite($handle, "\xEF\xBB\xBF");
        fputcsv($handle, ['factura', 'archivo', 'motivo', 'estado', 'observacion'], ';');
        foreach ($rows as $row) {
            fputcsv($handle, array_map(fn (mixed $value): string => $this->normalizeHumanText((string) $value), $row), ';');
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

    /**
     * @param array<string, string> $correction
     */
    private function getTargetPlane(array $correction): string
    {
        if (isset($correction['target_plane'])) {
            return $correction['target_plane'] === 'FURIPS2' ? '2' : '1';
        }

        return '1';
    }

    private function normalizeHumanText(string $value): string
    {
        $normalized = trim(str_replace("\xEF\xBB\xBF", '', $value));
        if ($normalized === '') {
            return '';
        }

        if (preg_match('//u', $normalized) !== 1) {
            $converted = @iconv('Windows-1252', 'UTF-8//IGNORE', $normalized);
            if (is_string($converted) && $converted !== '') {
                $normalized = $converted;
            }
        }

        if (str_contains($normalized, 'Ã') || str_contains($normalized, 'Â')) {
            $candidate = @mb_convert_encoding($normalized, 'ISO-8859-1', 'UTF-8');
            if (is_string($candidate)
                && $candidate !== ''
                && preg_match('//u', $candidate) === 1
                && $this->countMojibakeMarkers($candidate) < $this->countMojibakeMarkers($normalized)) {
                $normalized = $candidate;
            }
        }

        return trim($normalized);
    }

    private function countMojibakeMarkers(string $value): int
    {
        return substr_count($value, 'Ã') + substr_count($value, 'Â');
    }
}