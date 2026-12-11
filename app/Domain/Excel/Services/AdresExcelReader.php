<?php

declare(strict_types=1);

namespace App\Domain\Excel\Services;

use App\Domain\Glosas\Entities\GlosaRecord;
use RuntimeException;
use Shuchkin\SimpleXLSX;

final class AdresExcelReader
{
    /** @var array<int, string> */
    private const FACTURA_PATTERNS = ['factura', 'n[úu]mero.*cuenta', 'cuenta.*cobro', 'num.*fact'];
    /** @var array<int, string> */
    private const CODIGO_PATTERNS = ['c[oó]digo.*glosa', 'glosa.*c[oó]digo', 'cod.*glosa', 'tipo.*glosa'];
    /** @var array<int, string> */
    private const DESCRIPTION_PATTERNS = ['anotaci[oó]n', 'observaci[oó]n', 'texto.*glosa', 'descripci[oó]n.*glosa', 'motivo'];
    /** @var array<int, string> */
    private const CANTIDAD_RECLAMADA_PATTERNS = ['cantidad.*reclam', 'reclam.*cantidad', 'cant.*reclam'];
    /** @var array<int, string> */
    private const VALOR_RECLAMADO_PATTERNS = ['valor.*reclam', 'reclam.*valor', 'vlr.*reclam'];
    /** @var array<int, string> */
    private const CANTIDAD_APROBADA_PATTERNS = ['cantidad.*aprob', 'aprob.*cantidad', 'cant.*aprob'];
    /** @var array<int, string> */
    private const VALOR_APROBADO_PATTERNS = ['valor.*aprob', 'aprob.*valor', 'vlr.*aprob'];
    /** @var array<int, string> */
    private const VALOR_GLOSADO_PATTERNS = ['valor.*glos', 'glos.*valor', 'vlr.*glos'];
    /** @var array<int, string> */
    private const CONSECUTIVO_ITEM_PATTERNS = ['consecutivo.*item', 'item.*consecutivo'];

    /**
     * @return array<int, GlosaRecord>
     */
    public function readGlosas(string $filePath, bool $soloQuirurgicas2108 = true, int|string $sheet = 0): array
    {
        $xlsx = $this->parse($filePath);
        $sheetRows = $this->sheetRows($xlsx, $sheet);
        $headerContext = $this->resolveHeaderContext(
            $sheetRows,
            [self::FACTURA_PATTERNS, self::DESCRIPTION_PATTERNS],
        );

        if ($headerContext === null) {
            return [];
        }

        $headers = $headerContext['headers'];
        $rows = $headerContext['rows'];
        $headerRowIndex = $headerContext['header_row_index'];

        $colFactura = $this->findColumn($headers, self::FACTURA_PATTERNS);
        $colCodigo = $this->findColumn($headers, self::CODIGO_PATTERNS);
        $colDescripcion = $this->findColumn($headers, self::DESCRIPTION_PATTERNS);
        $colTipo = $this->findColumn($headers, ['tipo.*elemento', 'elemento']);
        $colCodigoElemento = $this->findColumn($headers, ['cod.*elemento', 'codigo.*elemento']);
        $colDescripcionElemento = $this->findColumn($headers, ['descripci[oó]n.*elemento']);
        $colCantidadReclamada = $this->findColumn($headers, self::CANTIDAD_RECLAMADA_PATTERNS);
        $colValorReclamado = $this->findColumn($headers, self::VALOR_RECLAMADO_PATTERNS);
        $colCantidadAprobada = $this->findColumn($headers, self::CANTIDAD_APROBADA_PATTERNS);
        $colValorAprobado = $this->findColumn($headers, self::VALOR_APROBADO_PATTERNS);
        $colValorGlosado = $this->findColumn($headers, self::VALOR_GLOSADO_PATTERNS);
        $colConsecutivoItem = $this->findColumn($headers, self::CONSECUTIVO_ITEM_PATTERNS);
        $colDescripcionSecundaria = $this->findColumn($headers, ['descripci[oó]n.*glosa', 'texto.*glosa']);

        $colRadicacion = $this->findColumn($headers, ['n[úu]mero.*radicaci[oó]n', 'radicaci[oó]n']);

        if ($colFactura === null) {
            throw new RuntimeException('No se encontró columna de número de factura en Hoja1.');
        }

        if ($colDescripcion === null) {
            throw new RuntimeException('No se encontró columna de descripción/anotación en Hoja1.');
        }

        $result = [];

        foreach ($rows as $index => $row) {
            $assoc = $this->associateRow($headers, $row);
            $factura = trim((string) ($assoc[$colFactura] ?? ''));
            if ($this->isBlank($factura)) {
                continue;
            }

            $descripcion = trim((string) ($assoc[$colDescripcion] ?? ''));
            $tipoElemento = trim((string) ($assoc[$colTipo] ?? ''));
            $codigo = trim((string) ($colCodigo !== null ? ($assoc[$colCodigo] ?? '') : ''));
            $descGlosaSec = $colDescripcionSecundaria !== null ? trim((string) ($assoc[$colDescripcionSecundaria] ?? '')) : '';

            if ($this->isBlank($codigo)) {
                $codigo = $this->extractCodeFromDescription($descripcion);
                if ($codigo === '' && $descGlosaSec !== '') {
                    $codigo = $this->extractCodeFromDescription($descGlosaSec);
                }
            }

            // Omitir filas resumen de factura que no tienen glosa (descripción y código vacíos)
            if ($this->isBlank($descripcion) && $this->isBlank($codigo) && $this->isBlank($descGlosaSec)) {
                continue;
            }

            if ($soloQuirurgicas2108 && ($codigo !== '2108' || mb_strtolower($tipoElemento) !== 'procedimientos')) {
                continue;
            }

            $result[] = new GlosaRecord(
                factura: $factura,
                codigoGlosa: $codigo,
                descripcion: $descripcion,
                filaExcel: $headerRowIndex + $index + 2,
                datosExtra: [
                    'tipo_elemento' => $tipoElemento,
                    'codigo_elemento' => trim((string) ($colCodigoElemento !== null ? ($assoc[$colCodigoElemento] ?? '') : '')),
                    'descripcion_elemento' => trim((string) ($colDescripcionElemento !== null ? ($assoc[$colDescripcionElemento] ?? '') : '')),
                    'cantidad_reclamada' => $colCantidadReclamada !== null ? $this->normalizeInteger($assoc[$colCantidadReclamada] ?? null) : 0,
                    'valor_reclamado' => $colValorReclamado !== null ? $this->normalizeInteger($assoc[$colValorReclamado] ?? null) : 0,
                    'cantidad_aprobada' => $colCantidadAprobada !== null ? $this->normalizeInteger($assoc[$colCantidadAprobada] ?? null) : 0,
                    'valor_aprobado' => $colValorAprobado !== null ? $this->normalizeInteger($assoc[$colValorAprobado] ?? null) : 0,
                    'valor_glosado' => $colValorGlosado !== null ? $this->normalizeInteger($assoc[$colValorGlosado] ?? null) : 0,
                    'consecutivo_item' => $colConsecutivoItem !== null ? $this->normalizeConsecutiveItem($assoc[$colConsecutivoItem] ?? null) : null,
                    'numero_radicacion' => $colRadicacion !== null ? trim((string) ($assoc[$colRadicacion] ?? '')) : '',
                ],
            );
        }

        return $result;
    }

    /**
     * @return array<string, array<string, int|string>>
     */
    public function readInvoiceSummary(string $filePath, int|string $sheet = 'Hoja2'): array
    {
        $xlsx = $this->parse($filePath);
        $headerContext = $this->resolveSummaryContext($xlsx, $sheet);
        if ($headerContext === null) {
            return [];
        }

        $headers = $headerContext['headers'];
        $rows = $headerContext['rows'];

        $colFactura = $this->findColumn($headers, ['n[úu]mero.*factura', 'factura']);
        $colRadicacion = $this->findColumn($headers, ['n[úu]mero.*radicaci[oó]n', 'radicaci[oó]n']);
        $colValorReclamado = $this->findColumn($headers, self::VALOR_RECLAMADO_PATTERNS);
        $colValorAprobado = $this->findColumn($headers, self::VALOR_APROBADO_PATTERNS);
        $colValorGlosado = $this->findColumn($headers, self::VALOR_GLOSADO_PATTERNS);

        if ($colFactura === null) {
            throw new RuntimeException('No se encontró columna de factura en la hoja consolidada.');
        }

        $summary = [];

        foreach ($rows as $row) {
            $assoc = $this->associateRow($headers, $row);
            $factura = trim((string) ($assoc[$colFactura] ?? ''));
            if ($this->isBlank($factura)) {
                continue;
            }

            $valorReclamado = $colValorReclamado !== null ? $this->normalizeInteger($assoc[$colValorReclamado] ?? null) : 0;
            $valorAprobado = $colValorAprobado !== null ? $this->normalizeInteger($assoc[$colValorAprobado] ?? null) : 0;
            $valorGlosado = $colValorGlosado !== null ? $this->normalizeInteger($assoc[$colValorGlosado] ?? null) : 0;
            $numeroRadicacion = $colRadicacion !== null ? trim((string) ($assoc[$colRadicacion] ?? '')) : '';

            if (!isset($summary[$factura])) {
                $summary[$factura] = [
                    'valor_reclamado' => $valorReclamado,
                    'valor_aprobado' => $valorAprobado,
                    'valor_glosado' => $valorGlosado,
                    'numero_radicacion' => $numeroRadicacion,
                ];
                continue;
            }

            $summary[$factura]['valor_reclamado'] = max($summary[$factura]['valor_reclamado'], $valorReclamado);
            $summary[$factura]['valor_aprobado'] = max($summary[$factura]['valor_aprobado'], $valorAprobado);
            $summary[$factura]['valor_glosado'] = max($summary[$factura]['valor_glosado'], $valorGlosado);
            if ($numeroRadicacion !== '' && ($summary[$factura]['numero_radicacion'] ?? '') === '') {
                $summary[$factura]['numero_radicacion'] = $numeroRadicacion;
            }
        }

        return $summary;
    }

    private function parse(string $filePath): SimpleXLSX
    {
        $xlsx = SimpleXLSX::parse($filePath);
        if ($xlsx === false) {
            throw new RuntimeException(SimpleXLSX::parseError());
        }

        return $xlsx;
    }

    /**
     * @return array<int, array<int, mixed>>
     */
    private function sheetRows(SimpleXLSX $xlsx, int|string $sheet): array
    {
        if (is_int($sheet)) {
            return $xlsx->rows($sheet);
        }

        $sheetNames = $xlsx->sheetNames();
        foreach ($sheetNames as $index => $sheetName) {
            if (mb_strtolower((string) $sheetName) === mb_strtolower($sheet)) {
                return $xlsx->rows($index);
            }
        }

        throw new RuntimeException(sprintf('No se encontró la hoja "%s".', $sheet));
    }

    /**
     * @param array<int, array<int, mixed>> $rows
     * @param array<int, array<int, string>> $requiredPatterns
     * @return array{headers: array<int, string>, rows: array<int, array<int, mixed>>, header_row_index: int}|null
     */
    private function resolveHeaderContext(array $rows, array $requiredPatterns): ?array
    {
        foreach ($rows as $rowIndex => $row) {
            $headers = $this->normalizeHeaders($row);
            if (!$this->hasRequiredColumns($headers, $requiredPatterns)) {
                continue;
            }

            return [
                'headers' => $headers,
                'rows' => array_slice($rows, $rowIndex + 1),
                'header_row_index' => $rowIndex,
            ];
        }

        return null;
    }

    /**
     * @return array{headers: array<int, string>, rows: array<int, array<int, mixed>>, header_row_index: int}|null
     */
    private function resolveSummaryContext(SimpleXLSX $xlsx, int|string $preferredSheet): ?array
    {
        $candidateSheets = [];

        if (is_int($preferredSheet)) {
            $candidateSheets[] = $preferredSheet;
        } else {
            foreach ($xlsx->sheetNames() as $index => $sheetName) {
                if (mb_strtolower((string) $sheetName) === mb_strtolower($preferredSheet)) {
                    $candidateSheets[] = $index;
                    break;
                }
            }
        }

        foreach (array_keys($xlsx->sheetNames()) as $index) {
            if (!in_array($index, $candidateSheets, true)) {
                $candidateSheets[] = $index;
            }
        }

        $bestContext = null;
        $bestScore = null;

        foreach ($candidateSheets as $sheetIndex) {
            $context = $this->resolveHeaderContext(
                $xlsx->rows($sheetIndex),
                [self::FACTURA_PATTERNS, self::VALOR_RECLAMADO_PATTERNS],
            );

            if ($context === null) {
                continue;
            }

            $score = $this->scoreSummarySheet($xlsx->sheetName($sheetIndex), $context['headers']);
            if ($bestScore === null || $score > $bestScore) {
                $bestScore = $score;
                $bestContext = $context;
            }
        }

        return $bestContext;
    }

    /**
     * @param array<int, mixed> $headerRow
     * @return array<int, string>
     */
    private function normalizeHeaders(array $headerRow): array
    {
        return array_map(static fn ($value): string => trim((string) ($value ?? '')), $headerRow);
    }

    /**
     * @param array<int, string> $headers
     * @param array<int, mixed> $row
     * @return array<string, mixed>
     */
    private function associateRow(array $headers, array $row): array
    {
        $assoc = [];
        foreach ($headers as $index => $header) {
            $assoc[$header] = $row[$index] ?? '';
        }

        return $assoc;
    }

    /**
     * @param array<int, string> $headers
     * @param array<int, string> $patterns
     */
    private function findColumn(array $headers, array $patterns): ?string
    {
        foreach ($patterns as $pattern) {
            foreach ($headers as $header) {
                if (preg_match('/' . $pattern . '/iu', $header) === 1) {
                    return $header;
                }
            }
        }

        return null;
    }

    /**
     * @param array<int, string> $headers
     * @param array<int, array<int, string>> $requiredPatterns
     */
    private function hasRequiredColumns(array $headers, array $requiredPatterns): bool
    {
        foreach ($requiredPatterns as $patternGroup) {
            if ($this->findColumn($headers, $patternGroup) === null) {
                return false;
            }
        }

        return true;
    }

    /**
     * @param array<int, string> $headers
     */
    private function scoreSummarySheet(string $sheetName, array $headers): int
    {
        $score = 0;
        $normalizedSheetName = mb_strtolower($sheetName);

        if (preg_match('/resumen|hoja/i', $sheetName) === 1) {
            $score += 3;
        }

        if ($this->findColumn($headers, self::DESCRIPTION_PATTERNS) === null) {
            $score += 3;
        }

        if ($this->findColumn($headers, self::CODIGO_PATTERNS) === null) {
            $score += 2;
        }

        if (!str_contains($normalizedSheetName, 'reporte') && !str_contains($normalizedSheetName, 'pagos')) {
            $score += 1;
        }

        return $score;
    }

    private function normalizeInteger(mixed $value): int
    {
        if ($value === null) {
            return 0;
        }

        $text = trim((string) $value);
        if ($this->isBlank($text)) {
            return 0;
        }

        $normalized = str_replace(['$', ' '], '', $text);

        if (str_contains($normalized, ',') && str_contains($normalized, '.')) {
            if (strrpos($normalized, ',') > strrpos($normalized, '.')) {
                $normalized = str_replace('.', '', $normalized);
                $normalized = str_replace(',', '.', $normalized);
            } else {
                $normalized = str_replace(',', '', $normalized);
            }
        } elseif (str_contains($normalized, ',')) {
            $parts = explode(',', $normalized);
            if (strlen((string) end($parts)) <= 2) {
                $normalized = str_replace(',', '.', $normalized);
            } else {
                $normalized = str_replace(',', '', $normalized);
            }
        }

        if (is_numeric($normalized)) {
            return (int) round((float) $normalized);
        }

        $digitsOnly = preg_replace('/\D+/', '', $normalized) ?? '';

        return $digitsOnly !== '' ? (int) $digitsOnly : 0;
    }

    private function normalizeConsecutiveItem(mixed $value): ?int
    {
        if ($value === null) {
            return null;
        }

        $text = trim((string) $value);
        if ($this->isBlank($text)) {
            return null;
        }

        return is_numeric($text) ? (int) round((float) $text) : null;
    }

    private function extractCodeFromDescription(string $text): string
    {
        preg_match('/\b(21\d{2}|22\d{2})\b/u', $text, $matches);

        return $matches[1] ?? '';
    }

    private function isBlank(?string $value): bool
    {
        if ($value === null) {
            return true;
        }

        $normalized = mb_strtolower(trim($value));

        return $normalized === '' || $normalized === 'nan' || $normalized === 'none';
    }
}