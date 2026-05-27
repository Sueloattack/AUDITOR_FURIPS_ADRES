<?php

declare(strict_types=1);

namespace App\Domain\Audit\Services;

use App\Domain\Audit\Contracts\SurgicalCatalogRepository;
use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Glosas\Entities\GlosaRecord;
use Throwable;

final class Glosa2108ProcedureProcessor
{
    public function __construct(
        private readonly FuripsCsvParser $parser,
        private readonly SurgicalCatalogRepository $catalogRepository,
    ) {
    }

    public function appliesTo(GlosaRecord $glosa): bool
    {
        return trim($glosa->codigoGlosa) === '2108'
            && $this->normalizeText((string) ($glosa->datosExtra['tipo_elemento'] ?? '')) === 'PROCEDIMIENTOS';
    }

    /**
     * @param array<int, GlosaRecord> $glosasFactura
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     * @return array{furips1_rows: array<int, array<int, string>>, furips2_rows: array<int, array<int, string>>, resultados_glosa: array<int, array<string, mixed>>, lineas_corregidas: int}
     */
    public function processInvoice(array $glosasFactura, array $furips1Rows, array $furips2Rows): array
    {
        if ($glosasFactura === []) {
            return [
                'furips1_rows' => $furips1Rows,
                'furips2_rows' => $furips2Rows,
                'resultados_glosa' => [],
                'lineas_corregidas' => 0,
            ];
        }

        usort($glosasFactura, static fn (GlosaRecord $left, GlosaRecord $right): int => $left->filaExcel <=> $right->filaExcel);

        $factura = $glosasFactura[0]->factura;
        $invoiceIndexes = $this->invoiceIndexes($furips2Rows, $factura);
        $usedIndexes = [];
        $replacementsByIndex = [];
        $skipIndexes = [];
        $touchedParentCodes = [];
        $touchedInvoices = [];
        $resultados = [];
        $lineasCorregidas = 0;

        foreach ($glosasFactura as $glosa) {
            $candidateIndex = $this->findCandidateIndex($furips2Rows, $invoiceIndexes, $usedIndexes, $glosa);
            if ($candidateIndex === null) {
                $resultados[] = $this->buildResultado($glosa, 'REQUIERE_REVISION', 'No se pudo ubicar una línea única del procedimiento en FURIPS2.', '', false);
                continue;
            }

            $originalRow = $furips2Rows[$candidateIndex];
            $surgeonCode = $this->resolveSurgeonCodeHint($glosa, $originalRow);
            $context = $this->resolveContext($glosa, $originalRow, $furips1Rows, $surgeonCode);

            if (trim((string) ($context['surgeon_code'] ?? '')) === '') {
                $resultados[] = $this->buildResultado($glosa, 'REQUIERE_REVISION', 'No se pudo inferir el honorario de cirujano desde la glosa, el honorario o el catálogo quirúrgico.', '', false);
                continue;
            }

            $usedIndexes[$candidateIndex] = true;
            $touchedParentCodes[$context['parent_code']] = true;
            $touchedInvoices[$glosa->factura] = true;
            $replacement = $this->buildReplacementRows($originalRow, $context, $furips2Rows, $invoiceIndexes, $usedIndexes);
            $replacementsByIndex[$candidateIndex] = $replacement['rows'];
            foreach ($replacement['consumed_indexes'] as $consumedIndex) {
                $usedIndexes[$consumedIndex] = true;
                $skipIndexes[$consumedIndex] = true;
            }
            $lineasCorregidas++;

            $resultados[] = $this->buildResultado(
                $glosa,
                'SUBSANADO_FIRME',
                $this->buildDetalleResultado($context, $replacement),
                $context['surgeon_code'],
                false,
            );
        }

        $furips2OutputRows = [];
        foreach ($furips2Rows as $index => $row) {
            if (isset($replacementsByIndex[$index])) {
                foreach ($replacementsByIndex[$index] as $replacement) {
                    $furips2OutputRows[] = $replacement;
                }
                continue;
            }

            if (isset($skipIndexes[$index])) {
                continue;
            }

            if ($this->isParentRow($row) && isset($touchedParentCodes[$this->parser->field($row, Furips2Schema::INDEX_CODIGO)])) {
                continue;
            }

            $furips2OutputRows[] = $row;
        }

        if ($touchedInvoices !== []) {
            $furips1Rows = $this->updateFurips1Totals($furips1Rows, $furips2OutputRows, array_keys($touchedInvoices));
        }

        return [
            'furips1_rows' => $furips1Rows,
            'furips2_rows' => $furips2OutputRows,
            'resultados_glosa' => $resultados,
            'lineas_corregidas' => $lineasCorregidas,
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<int, int> $invoiceIndexes
     * @param array<int, bool> $usedIndexes
     */
    private function findCandidateIndex(array $furips2Rows, array $invoiceIndexes, array $usedIndexes, GlosaRecord $glosa): ?int
    {
        $code = mb_strtoupper(trim((string) ($glosa->datosExtra['codigo_elemento'] ?? '')));
        $description = $this->normalizeText((string) ($glosa->datosExtra['descripcion_elemento'] ?? ''));
        $valorGlosado = (int) ($glosa->datosExtra['valor_glosado'] ?? 0);

        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            if ($code !== '' && mb_strtoupper($this->parser->field($row, Furips2Schema::INDEX_CODIGO)) === $code && $this->rowValue($row) === $valorGlosado) {
                return $index;
            }
        }

        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            $rowDescription = $this->normalizeText($this->parser->field($row, Furips2Schema::INDEX_DESCRIPCION));
            if ($description !== '' && ($rowDescription === $description || str_contains($rowDescription, $description) || str_contains($description, $rowDescription)) && $this->rowValue($row) === $valorGlosado) {
                return $index;
            }
        }

        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            if ($code !== '' && mb_strtoupper($this->parser->field($row, Furips2Schema::INDEX_CODIGO)) === $code) {
                return $index;
            }
        }

        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            if ($description !== '' && $this->normalizeText($this->parser->field($row, Furips2Schema::INDEX_DESCRIPCION)) === $description) {
                return $index;
            }
        }

        return null;
    }

    /**
     * @param array<int, string> $originalRow
     * @param array<string, mixed> $context
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<int, int> $invoiceIndexes
     * @param array<int, bool> $usedIndexes
     * @return array{rows: array<int, array<int, string>>, consumed_indexes: array<int, int>, generated_roles: array<int, string>}
     */
    private function buildReplacementRows(array $originalRow, array $context, array $furips2Rows, array $invoiceIndexes, array $usedIndexes): array
    {
        $group = (int) ($context['group'] ?? 0);
        $parentCode = (string) $context['parent_code'];
        $parentDescription = (string) $context['parent_description'];
        $surgeonCode = (string) $context['surgeon_code'];
        $percentage = (int) ($context['percentage'] ?? 100);

        $parentRow = [
            $this->parser->field($originalRow, Furips2Schema::INDEX_FACTURA),
            $this->parser->field($originalRow, Furips2Schema::INDEX_CONSECUTIVO),
            Furips2Schema::PARENT_SERVICE_TYPE,
            $parentCode,
            substr($parentDescription, 0, 100),
            Furips2Schema::PARENT_QUANTITY,
            Furips2Schema::PARENT_VALUES,
            Furips2Schema::PARENT_VALUES,
            Furips2Schema::PARENT_VALUES,
        ];

        $surgeonRow = $originalRow;
        $surgeonRow[Furips2Schema::INDEX_CODIGO] = $surgeonCode;
        $surgeonRow[Furips2Schema::INDEX_DESCRIPCION] = $this->formatDescription('esp', $parentCode, $group);

        $rows = [$parentRow, $surgeonRow];
        $consumedIndexes = [];
        $generatedRoles = ['esp'];

        foreach (['ane', 'ayu', 'sal', 'mat'] as $role) {
            $component = $this->resolveComponentRow($role, $originalRow, $context, $furips2Rows, $invoiceIndexes, $usedIndexes, $percentage);
            if ($component === null) {
                continue;
            }

            if ($component['source_index'] !== null) {
                $consumedIndexes[] = $component['source_index'];
            }

            $rows[] = $component['row'];
            $generatedRoles[] = $role;
        }

        return [
            'rows' => $rows,
            'consumed_indexes' => $consumedIndexes,
            'generated_roles' => $generatedRoles,
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array<int, int>
     */
    private function invoiceIndexes(array $furips2Rows, string $factura): array
    {
        $result = [];
        foreach ($furips2Rows as $index => $row) {
            if ($this->parser->field($row, Furips2Schema::INDEX_FACTURA) === trim($factura)) {
                $result[] = $index;
            }
        }

        return $result;
    }

    /**
     * @param array<int, string> $row
     */
    private function isParentRow(array $row): bool
    {
        return trim($this->parser->field($row, Furips2Schema::INDEX_TIPO)) === Furips2Schema::PARENT_SERVICE_TYPE
            && $this->rowQuantity($row) === 0
            && $this->rowValue($row) === 0;
    }

    /**
     * @param array<int, string> $row
     */
    private function rowQuantity(array $row): int
    {
        return $this->toInt($this->parser->field($row, Furips2Schema::INDEX_CANTIDAD));
    }

    /**
     * @param array<int, string> $row
     */
    private function rowValue(array $row): int
    {
        return $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
    }

    private function toInt(string $value): int
    {
        return is_numeric($value) ? (int) round((float) $value) : 0;
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, string> $originalRow
     * @return array<string, mixed>
     */
    private function resolveContext(GlosaRecord $glosa, array $originalRow, array $furips1Rows, ?string $surgeonCodeFromText): array
    {
        $parentCode = trim((string) ($glosa->datosExtra['codigo_elemento'] ?? $this->parser->field($originalRow, Furips2Schema::INDEX_CODIGO)));
        $parentDescription = trim((string) ($glosa->datosExtra['descripcion_elemento'] ?? $this->parser->field($originalRow, Furips2Schema::INDEX_DESCRIPCION)));
        if ($parentDescription === '') {
            $parentDescription = $this->parser->field($originalRow, Furips2Schema::INDEX_DESCRIPCION);
        }

        $procedure = null;
        $tariff = null;
        $group = 0;
        $componentCodes = [];
        $resolvedSurgeonCode = $surgeonCodeFromText ?? trim($this->parser->field($originalRow, Furips2Schema::INDEX_CODIGO));

        try {
            $procedure = $this->catalogRepository->findProcedure($parentCode);
            if ($procedure === null && $surgeonCodeFromText !== null) {
                $procedure = $this->catalogRepository->findProcedureBySurgeonCode($surgeonCodeFromText);
            }

            if ($procedure !== null) {
                $parentCode = trim((string) ($procedure['codigo_soat'] ?? $parentCode));
                $parentDescription = trim((string) ($procedure['nombre_procedimiento'] ?? $parentDescription));
                $resolvedSurgeonCode = trim((string) ($procedure['codigo_honorario'] ?? $resolvedSurgeonCode));
                $group = $this->toInt((string) ($procedure['grupo_quirurgico'] ?? '0'));
            }

            if ($group === 0 && $resolvedSurgeonCode !== '') {
                $renombre = $this->catalogRepository->findRenombre($resolvedSurgeonCode);
                $group = $this->extractGroupFromText((string) ($renombre['nombre_completo'] ?? ''));
            }

            $year = $this->resolveInvoiceYear($furips1Rows, $glosa->factura);
            if ($resolvedSurgeonCode !== '') {
                $tariff = $this->catalogRepository->findTariff($resolvedSurgeonCode, $year);
                if ($tariff !== null && $group === 0) {
                    $group = $this->toInt((string) ($tariff['grupo'] ?? '0'));
                }
            }

            if ($group > 0) {
                $componentCodes = $this->groupCodesByType($this->catalogRepository->findGroupCodes((string) $group));
            }
        } catch (Throwable) {
            $procedure = null;
            $tariff = null;
            $componentCodes = [];
        }

        $percentage = $this->detectPercentage($this->rowValue($originalRow), $tariff, 'especialista');

        return [
            'parent_code' => $parentCode,
            'parent_description' => $parentDescription,
            'surgeon_code' => $resolvedSurgeonCode,
            'group' => $group,
            'percentage' => $percentage,
            'tariff' => $tariff,
            'component_codes' => $componentCodes,
            'procedure' => $procedure,
        ];
    }

    /**
     * @param array<string, mixed> $context
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<int, int> $invoiceIndexes
     * @param array<int, bool> $usedIndexes
     * @return array{row: array<int, string>, source_index: int|null}|null
     */
    private function resolveComponentRow(string $role, array $originalRow, array $context, array $furips2Rows, array $invoiceIndexes, array $usedIndexes, int $percentage): ?array
    {
        $expectedValue = $this->expectedComponentValue($context['tariff'] ?? null, $role, $percentage);
        $targetCode = (string) (($context['component_codes'][$role] ?? '') ?: '');
        if ($expectedValue <= 0 || $targetCode === '') {
            return null;
        }

        $foundIndex = $this->findExistingComponentIndex($role, $furips2Rows, $invoiceIndexes, $usedIndexes, $targetCode, $expectedValue, $context['tariff'] ?? null);
        if ($foundIndex !== null) {
            $row = $furips2Rows[$foundIndex];
            $row[Furips2Schema::INDEX_CONSECUTIVO] = $this->parser->field($originalRow, Furips2Schema::INDEX_CONSECUTIVO);
            $row[Furips2Schema::INDEX_CODIGO] = $targetCode;
            $row[Furips2Schema::INDEX_DESCRIPCION] = $this->formatDescription($role, (string) $context['parent_code'], (int) ($context['group'] ?? 0));

            return ['row' => $row, 'source_index' => $foundIndex];
        }

        $row = $originalRow;
        $row[Furips2Schema::INDEX_CODIGO] = $targetCode;
        $row[Furips2Schema::INDEX_DESCRIPCION] = $this->formatDescription($role, (string) $context['parent_code'], (int) ($context['group'] ?? 0));
        $row[Furips2Schema::INDEX_CANTIDAD] = '1';
        $row[Furips2Schema::INDEX_VALOR_UNITARIO] = (string) $expectedValue;
        $row[Furips2Schema::INDEX_VALOR_TOTAL] = (string) $expectedValue;
        $row[Furips2Schema::INDEX_VALOR_RECLAMADO] = (string) $expectedValue;

        return ['row' => $row, 'source_index' => null];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<int, int> $invoiceIndexes
     * @param array<int, bool> $usedIndexes
     */
    private function findExistingComponentIndex(string $role, array $furips2Rows, array $invoiceIndexes, array $usedIndexes, string $targetCode, int $expectedValue, ?array $tariff): ?int
    {
        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            $rowCode = $this->parser->field($row, Furips2Schema::INDEX_CODIGO);
            if ($rowCode === $targetCode && $this->isNear($this->rowValue($row), $expectedValue)) {
                return $index;
            }
        }

        foreach ($invoiceIndexes as $index) {
            if (isset($usedIndexes[$index])) {
                continue;
            }

            $row = $furips2Rows[$index];
            if ($this->isParentRow($row)) {
                continue;
            }

            $renombre = $this->safeFindRenombre($this->parser->field($row, Furips2Schema::INDEX_CODIGO));
            if (($renombre['tipo'] ?? '') !== $role) {
                continue;
            }

            if ($tariff !== null && $this->detectPercentage($this->rowValue($row), $tariff, $this->tariffPrefix($role)) !== $this->detectPercentage($expectedValue, $tariff, $this->tariffPrefix($role))) {
                continue;
            }

            if ($this->isNear($this->rowValue($row), $expectedValue)) {
                return $index;
            }
        }

        return null;
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     * @param array<int, string> $facturas
     * @return array<int, array<int, string>>
     */
    private function updateFurips1Totals(array $furips1Rows, array $furips2Rows, array $facturas): array
    {
        $facturasObjetivo = array_fill_keys(array_map('trim', $facturas), true);
        $totalsByInvoice = [];

        foreach ($furips2Rows as $row) {
            $factura = trim($this->parser->field($row, Furips2Schema::INDEX_FACTURA));
            if ($factura === '' || !isset($facturasObjetivo[$factura])) {
                continue;
            }

            if (trim($this->parser->field($row, Furips2Schema::INDEX_TIPO)) === '3') {
                continue;
            }

            if (!isset($totalsByInvoice[$factura])) {
                $totalsByInvoice[$factura] = ['facturado' => 0, 'reclamado' => 0];
            }

            $totalsByInvoice[$factura]['facturado'] += $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL));
            $totalsByInvoice[$factura]['reclamado'] += $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
        }

        foreach ($furips1Rows as $index => $row) {
            $factura = trim($this->parser->field($row, Furips1Schema::INDEX_FACTURA));
            if ($factura === '' || !isset($totalsByInvoice[$factura])) {
                continue;
            }

            $furips1Rows[$index][96] = (string) $totalsByInvoice[$factura]['facturado'];
            $furips1Rows[$index][97] = (string) $totalsByInvoice[$factura]['reclamado'];
        }

        return $furips1Rows;
    }

    /**
     * @param array<int, array<string, mixed>> $entries
     * @return array<string, string>
     */
    private function groupCodesByType(array $entries): array
    {
        $result = [];
        foreach ($entries as $entry) {
            $type = (string) ($entry['tipo'] ?? '');
            if (!in_array($type, ['esp', 'ane', 'ayu', 'sal', 'mat'], true)) {
                continue;
            }

            if (!isset($result[$type])) {
                $result[$type] = trim((string) ($entry['codigo_honorario'] ?? ''));
            }
        }

        return $result;
    }

    private function detectPercentage(int $chargedValue, ?array $tariff, string $prefix): int
    {
        if ($chargedValue <= 0 || $tariff === null) {
            return 100;
        }

        $candidates = [];
        foreach ([100, 75, 50] as $percentage) {
            $reference = $this->tariffValue($tariff, $prefix, $percentage);
            if ($reference <= 0) {
                continue;
            }

            if ($this->isNear($chargedValue, $reference)) {
                return $percentage;
            }

            $candidates[] = ['difference' => abs($chargedValue - $reference), 'percentage' => $percentage];
        }

        if ($candidates === []) {
            return 100;
        }

        usort($candidates, static fn (array $left, array $right): int => $left['difference'] <=> $right['difference']);

        return (int) $candidates[0]['percentage'];
    }

    private function expectedComponentValue(?array $tariff, string $role, int $percentage): int
    {
        if ($tariff === null) {
            return 0;
        }

        return $this->tariffValue($tariff, $this->tariffPrefix($role), $percentage);
    }

    private function tariffValue(array $tariff, string $prefix, int $percentage): int
    {
        return $this->toInt((string) ($tariff[sprintf('%s_%d', $prefix, $percentage)] ?? '0'));
    }

    private function tariffPrefix(string $role): string
    {
        return match ($role) {
            'esp' => 'especialista',
            'ane' => 'anestesiologia',
            'ayu' => 'ayudantia',
            'sal' => 'derechos_sala',
            'mat' => 'materiales',
            default => 'especialista',
        };
    }

    private function formatDescription(string $role, string $parentCode, int $group): string
    {
        if ($group > 0) {
            return match ($role) {
                'esp' => Furips2Schema::formatDescription(Furips2Schema::SURGEON_DESCRIPTION_FORMAT, $parentCode, $group),
                'ane' => Furips2Schema::formatDescription(Furips2Schema::ANESTHESIA_DESCRIPTION_FORMAT, $parentCode, $group),
                'ayu' => Furips2Schema::formatDescription(Furips2Schema::ASSISTANCE_DESCRIPTION_FORMAT, $parentCode, $group),
                'sal' => Furips2Schema::formatDescription(Furips2Schema::ROOM_DESCRIPTION_FORMAT, $parentCode, $group),
                'mat' => Furips2Schema::formatDescription(Furips2Schema::MATERIAL_DESCRIPTION_FORMAT, $parentCode, $group),
                default => substr($parentCode, 0, 100),
            };
        }

        return match ($role) {
            'esp' => substr(sprintf('%s HONORARIOS CIRUJANO', $parentCode), 0, 100),
            'ane' => substr(sprintf('%s HONORARIOS ANESTESIA', $parentCode), 0, 100),
            'ayu' => substr(sprintf('%s HONORARIOS AYUDANTIA', $parentCode), 0, 100),
            'sal' => substr(sprintf('%s DERECHOS DE SALA', $parentCode), 0, 100),
            'mat' => substr(sprintf('%s MATERIALES', $parentCode), 0, 100),
            default => substr($parentCode, 0, 100),
        };
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     */
    private function resolveInvoiceYear(array $furips1Rows, string $factura): ?int
    {
        foreach ($furips1Rows as $row) {
            if (trim($this->parser->field($row, Furips1Schema::INDEX_FACTURA)) !== trim($factura)) {
                continue;
            }

            $year = Furips1Schema::extractDischargeYear($this->parser->field($row, Furips1Schema::INDEX_FECHA_EGRESO));
            if ($year === null) {
                $year = Furips1Schema::extractDischargeYear($this->parser->field($row, 79));
            }

            if ($year !== null) {
                return (int) $year;
            }
        }

        return null;
    }

    private function extractGroupFromText(string $value): int
    {
        if (preg_match('/GRUPO\s*(\d{1,2})/i', $value, $matches) === 1) {
            return (int) $matches[1];
        }

        return 0;
    }

    /**
     * @return array<string, mixed>|null
     */
    private function safeFindRenombre(string $codigo): ?array
    {
        try {
            return $this->catalogRepository->findRenombre($codigo);
        } catch (Throwable) {
            return null;
        }
    }

    private function isNear(int $currentValue, int $referenceValue): bool
    {
        if ($referenceValue <= 0) {
            return $currentValue === 0;
        }

        return abs($currentValue - $referenceValue) / $referenceValue <= 0.05;
    }

    /**
     * @param array<string, mixed> $context
     * @param array{rows: array<int, array<int, string>>, consumed_indexes: array<int, int>, generated_roles: array<int, string>} $replacement
     */
    private function buildDetalleResultado(array $context, array $replacement): string
    {
        $roles = array_map(
            static fn (string $role): string => match ($role) {
                'esp' => 'cirujano',
                'ane' => 'anestesia',
                'ayu' => 'ayudantia',
                'sal' => 'sala',
                'mat' => 'materiales',
                default => $role,
            },
            $replacement['generated_roles'],
        );

        return sprintf(
            'Bloque quirúrgico reconstruido con padre %s, grupo %02d y porcentaje %d%%. Componentes: %s.',
            (string) $context['parent_code'],
            (int) ($context['group'] ?? 0),
            (int) ($context['percentage'] ?? 100),
            implode(', ', $roles),
        );
    }

    private function normalizeText(string $value): string
    {
        $normalized = mb_strtoupper(trim($value));
        $transliterated = iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $normalized);
        if ($transliterated !== false) {
            $normalized = $transliterated;
        }

        $normalized = preg_replace('/[^A-Z0-9 ]+/', ' ', $normalized) ?? $normalized;

        return trim(preg_replace('/\s+/', ' ', $normalized) ?? $normalized);
    }

    private function extractSurgeonCode(string $descripcionGlosa): ?string
    {
        if (preg_match('/\b(39\d{3})\s+CIRUJANO\b/i', $descripcionGlosa, $matches) === 1) {
            return $matches[1];
        }

        return null;
    }

    /**
     * @param array<int, string> $originalRow
     */
    private function resolveSurgeonCodeHint(GlosaRecord $glosa, array $originalRow): ?string
    {
        $fromDescription = $this->extractSurgeonCode($glosa->descripcion);
        if ($fromDescription !== null) {
            return $fromDescription;
        }

        foreach ([
            mb_strtoupper(trim((string) ($glosa->datosExtra['codigo_elemento'] ?? ''))),
            mb_strtoupper(trim($this->parser->field($originalRow, Furips2Schema::INDEX_CODIGO))),
        ] as $candidateCode) {
            if (!preg_match('/^39\d{3}$/', $candidateCode)) {
                continue;
            }

            if ($this->catalogRepository->findProcedureBySurgeonCode($candidateCode) !== null) {
                return $candidateCode;
            }
        }

        return null;
    }

    /**
     * @return array<string, mixed>
     */
    private function buildResultado(GlosaRecord $glosa, string $estado, string $detalle, string $codigoHonorario, bool $repetida): array
    {
        return [
            'fila_excel' => $glosa->filaExcel,
            'factura' => $glosa->factura,
            'codigo_glosa' => $glosa->codigoGlosa,
            'codigo_padre' => (string) ($glosa->datosExtra['codigo_elemento'] ?? ''),
            'codigo_honorario' => $codigoHonorario,
            'estado' => $estado,
            'detalle' => $detalle,
            'repetida' => $repetida,
        ];
    }
}