<?php

declare(strict_types=1);

namespace App\Domain\Reconditioning\Services;

use App\Domain\Excel\Services\AdresExcelReader;
use App\Domain\Glosas\Entities\GlosaRecord;
use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

final class FuripsReconditioner
{
    public function __construct(
        private readonly AdresExcelReader $excelReader,
        private readonly FuripsCsvParser $parser,
    ) {
    }

    /**
     * @param array<int, string> $facturasObjetivo
     * @param callable(string, string): void $logger
     * @return array<string, mixed>
     */
    public function handle(
        string $jobId,
        string $excelStoragePath,
        string $furips1StoragePath,
        string $furips2StoragePath,
        string $modoTarget,
        array $facturasObjetivo,
        callable $logger,
    ): array {
        $startedAt = microtime(true);
        $modoTarget = $this->normalizeMode($modoTarget);

        $excelPath = Storage::disk('local')->path($excelStoragePath);
        $furips1Path = Storage::disk('local')->path($furips1StoragePath);
        $furips2Path = Storage::disk('local')->path($furips2StoragePath);

        $glosas = $this->excelReader->readGlosas($excelPath, false, 0);
        $summary = $this->excelReader->readInvoiceSummary($excelPath);
        $furips1Rows = $this->parser->parse($furips1Path, Furips1Schema::COLUMN_COUNT) ?? [];
        $furips2Rows = $this->parser->parse($furips2Path, Furips2Schema::COLUMN_COUNT) ?? [];

        if ($furips2Rows === []) {
            throw new RuntimeException('No se pudo cargar FURIPS2 o el archivo está vacío.');
        }

        $targets = $this->normalizeTargets($facturasObjetivo);
        if ($targets !== []) {
            $summary = array_filter(
                $summary,
                static fn (string $factura): bool => in_array($factura, $targets, true),
                ARRAY_FILTER_USE_KEY,
            );
            $glosas = array_values(array_filter(
                $glosas,
                static fn ($glosa): bool => in_array($glosa->factura, $targets, true),
            ));
            $logger(sprintf('[FILTRO] Facturas objetivo recibidas para reacondicionamiento: %d', count($targets)), 'INFO');
        }

        $facturasEnF2 = [];
        foreach ($furips2Rows as $row) {
            $factura = trim($this->parser->field($row, Furips2Schema::INDEX_FACTURA));
            if ($factura !== '') {
                $facturasEnF2[$factura] = true;
            }
        }

        $summary = array_filter(
            $summary,
            static fn (string $factura): bool => isset($facturasEnF2[$factura]),
            ARRAY_FILTER_USE_KEY,
        );

        $logger(sprintf('[REACOND] Registros Hoja1: %d', count($glosas)), 'INFO');
        $logger(sprintf('[REACOND] Facturas Hoja2: %d', count($summary)), 'INFO');
        $logger(sprintf('[REACOND] Filas FURIPS1: %d', count($furips1Rows)), 'INFO');
        $logger(sprintf('[REACOND] Filas FURIPS2: %d', count($furips2Rows)), 'INFO');
        $logger(sprintf('[REACOND] Modo target F1: %s', $modoTarget), 'INFO');

        $glosasPorFactura = [];
        $glosasRegistrosPorFactura = [];
        foreach ($glosas as $glosa) {
            $glosasPorFactura[$glosa->factura] = ($glosasPorFactura[$glosa->factura] ?? 0) + 1;
            $glosasRegistrosPorFactura[$glosa->factura][] = $glosa;
        }

        $sumaF2PorFactura = [];
        $furips2RowsPorFactura = [];
        foreach ($furips2Rows as $row) {
            $factura = trim($this->parser->field($row, Furips2Schema::INDEX_FACTURA));
            if ($factura === '') {
                continue;
            }

            $sumaF2PorFactura[$factura] = ($sumaF2PorFactura[$factura] ?? 0) + $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL));
            $furips2RowsPorFactura[$factura][] = $row;
        }

        ksort($summary);

        $resumenFacturas = [];
        $facturasElegibles = [];
        $objetivosPorFactura = [];
        $resumenFacturasMap = [];

        foreach ($summary as $factura => $values) {
            $valorReclamado = (int) ($values['valor_reclamado'] ?? 0);
            $valorAprobado = (int) ($values['valor_aprobado'] ?? 0);
            $valorGlosado = (int) ($values['valor_glosado'] ?? 0);
            [$tipoObjetivo, $valorObjetivo] = $this->resolveTarget($valorReclamado, $valorAprobado, $valorGlosado, $modoTarget);
            $clasificacion = $this->classifyInvoice($valorReclamado, $valorAprobado, $valorGlosado);

            $estado = $valorGlosado <= 0 ? 'PAGADA' : 'MANEJAR';
            $observacion = $valorGlosado <= 0
                ? 'SIN GLOSA (PAGADA)'
                : sprintf('REACONDICION PHP %s: selección determinística por glosa sobre FURIPS2.', $clasificacion);
            if ($estado === 'MANEJAR') {
                $facturasElegibles[$factura] = true;
            }

            $porcentaje = $valorReclamado > 0
                ? round(($valorGlosado / $valorReclamado) * 100, 2)
                : 0.0;

            $sumaF2Actual = $sumaF2PorFactura[$factura] ?? 0;
            $objetivosPorFactura[$factura] = [
                'tipo_objetivo' => $tipoObjetivo,
                'valor_objetivo' => $valorObjetivo,
            ];

            $resumenFactura = [
                'factura' => $factura,
                'valor_reclamado' => $valorReclamado,
                'valor_aprobado' => $valorAprobado,
                'valor_glosado' => $valorGlosado,
                'porcentaje_glosa' => $porcentaje,
                'estado' => $estado,
                'glosas_factura' => $glosasPorFactura[$factura] ?? 0,
                'observacion' => $observacion,
                'clasificacion' => $clasificacion,
                'tipo_objetivo' => $tipoObjetivo,
                'valor_objetivo' => $valorObjetivo,
                'sum_f2_actual' => $sumaF2Actual,
            ];
            $resumenFacturas[] = $resumenFactura;
            $resumenFacturasMap[$factura] = &$resumenFacturas[array_key_last($resumenFacturas)];
        }

        $furips2Out = [];
        $guardrailSummary = [
            'ok' => true,
            'revertido' => false,
            'facturas_con_diferencia' => 0,
            'facturas_revertidas' => 0,
            'detalle' => [],
        ];
        foreach (array_keys($facturasElegibles) as $factura) {
            $invoiceRows = $furips2RowsPorFactura[$factura] ?? [];
            if ($invoiceRows === []) {
                continue;
            }

            $glosasFactura = $glosasRegistrosPorFactura[$factura] ?? [];
            $summaryValues = $summary[$factura] ?? ['valor_reclamado' => 0, 'valor_aprobado' => 0, 'valor_glosado' => 0];
            $clasificacion = $this->classifyInvoice(
                (int) ($summaryValues['valor_reclamado'] ?? 0),
                (int) ($summaryValues['valor_aprobado'] ?? 0),
                (int) ($summaryValues['valor_glosado'] ?? 0),
            );

            $rebuildRows = $this->rebuildInvoiceRows($invoiceRows, $glosasFactura, $clasificacion);
            $guardrailDecision = $this->applyEconomicGuardrail(
                $factura,
                $invoiceRows,
                $rebuildRows,
                $objetivosPorFactura[$factura] ?? ['tipo_objetivo' => 'glosado', 'valor_objetivo' => 0],
            );

            if (($guardrailDecision['revertido'] ?? false) === true) {
                $guardrailSummary['ok'] = false;
                $guardrailSummary['revertido'] = true;
                $guardrailSummary['facturas_revertidas']++;
            }

            if (($guardrailDecision['diferencia'] ?? 0) !== 0) {
                $guardrailSummary['facturas_con_diferencia']++;
            }

            $guardrailSummary['detalle'][$factura] = $guardrailDecision;

            if (isset($resumenFacturasMap[$factura])) {
                $resumenFacturasMap[$factura]['sum_f2_actual'] = $guardrailDecision['sum_f2_valor_resultante'];
                $resumenFacturasMap[$factura]['observacion'] = $guardrailDecision['revertido']
                    ? sprintf('GUARDRAIL ECONOMICO: %s', $guardrailDecision['motivo'])
                    : $resumenFacturasMap[$factura]['observacion'];
            }

            foreach ($guardrailDecision['rows'] as $outputRow) {
                $furips2Out[] = $outputRow;
            }
        }

        $furips1Out = [];
        $sumasF2Seleccionadas = $this->sumSelectedInvoices($furips2Out);
        foreach ($furips1Rows as $row) {
            $factura = trim($this->parser->field($row, Furips1Schema::INDEX_FACTURA));
            if ($factura === '' || !isset($facturasElegibles[$factura])) {
                continue;
            }

            $outputRow = $row;
            $valorFinalFactura = $sumasF2Seleccionadas[$factura] ?? 0;
            $outputRow[96] = (string) max(0, $valorFinalFactura);
            $outputRow[97] = (string) max(0, $valorFinalFactura);
            $furips1Out[] = $outputRow;
        }

        $conciliacionF2 = $this->buildConciliation($furips2Out, $summary, $objetivosPorFactura);
        foreach ($conciliacionF2 as $factura => &$conciliacion) {
            $guardrail = $guardrailSummary['detalle'][$factura] ?? null;
            if ($guardrail === null) {
                continue;
            }

            $conciliacion['revertido'] = (bool) ($guardrail['revertido'] ?? false);
            $conciliacion['diferencia_valor'] = (int) ($guardrail['diferencia'] ?? 0);
            $conciliacion['sum_f2_valor_original'] = (int) ($guardrail['sum_original'] ?? 0);
            $conciliacion['guardrail_motivo'] = (string) ($guardrail['motivo'] ?? '');
        }
        unset($conciliacion);

        $processedDirectory = sprintf('jobs/%s/processed', $jobId);
        Storage::disk('local')->makeDirectory($processedDirectory);

        $furips1OutputStoragePath = sprintf('%s/FURIPS1_reacondicionado_%s.txt', $processedDirectory, $jobId);
        $furips2OutputStoragePath = sprintf('%s/FURIPS2_reacondicionado_%s.txt', $processedDirectory, $jobId);
        $reportStoragePath = sprintf('%s/reporte_reacondicionamiento_%s.csv', $processedDirectory, $jobId);

        $this->parser->save($furips1Out, Storage::disk('local')->path($furips1OutputStoragePath));
        $this->parser->save($furips2Out, Storage::disk('local')->path($furips2OutputStoragePath));
        $this->writeReportCsv($reportStoragePath, $resumenFacturas);

        $validacionOk = 0;
        foreach ($conciliacionF2 as $conciliacion) {
            if (($conciliacion['ok'] ?? false) === true) {
                $validacionOk++;
            }
        }

        $duracionSegundos = round(microtime(true) - $startedAt, 2);
        $duracionHumana = $this->formatDuration($duracionSegundos);

        $logger(sprintf('[REACOND] Facturas con glosa a reconstruir: %d', count($facturasElegibles)), 'INFO');
        $logger(sprintf('[REACOND] FURIPS1 reacondicionado: %s', pathinfo($furips1OutputStoragePath, PATHINFO_BASENAME)), 'INFO');
        $logger(sprintf('[REACOND] FURIPS2 reacondicionado: %s', pathinfo($furips2OutputStoragePath, PATHINFO_BASENAME)), 'INFO');
        $logger(sprintf('[REACOND] Validación facturas OK: %d/%d', $validacionOk, count($conciliacionF2)), 'INFO');
        $logger(sprintf('[REACOND] Este proceso se demoró %s', $duracionHumana), 'INFO');

        return [
            'furips1_reacondicionado' => $furips1OutputStoragePath,
            'furips2_reacondicionado' => $furips2OutputStoragePath,
            'reporte_reacondicionamiento' => $reportStoragePath,
            'resumen_facturas' => $resumenFacturas,
            'resumen_control' => [
                'glosas_totales_excel' => count($glosas),
                'glosas_a_manejar' => array_sum(array_intersect_key($glosasPorFactura, $facturasElegibles)),
                'facturas_totales' => count($resumenFacturas),
                'facturas_a_manejar' => count($facturasElegibles),
                'facturas_excluidas' => max(0, count($resumenFacturas) - count($facturasElegibles)),
                'modo_target' => $modoTarget,
                'validacion_ok' => $validacionOk,
                'validacion_total' => count($conciliacionF2),
                'duracion_segundos' => $duracionSegundos,
                'duracion_humana' => $duracionHumana,
                'motor_php_estado' => 'parcial',
                'motor_php_capacidades' => 'f1_recalculado_desde_f2+f2_seleccion_por_glosa+guardrail_economico',
            ],
            'duracion_segundos' => $duracionSegundos,
            'duracion_humana' => $duracionHumana,
            'conciliacion_f2' => $conciliacionF2,
            'guardrail_economico' => $guardrailSummary,
            'filter_result' => [
                'facturas_objetivo_count' => count($targets),
                'facturas_hoja2_count' => count($summary),
                'facturas_elegibles_count' => count($facturasElegibles),
            ],
        ];
    }

    /**
     * @param array<int, string> $facturasObjetivo
     * @return array<int, string>
     */
    private function normalizeTargets(array $facturasObjetivo): array
    {
        $result = [];
        foreach ($facturasObjetivo as $factura) {
            $normalized = mb_strtoupper(trim($factura));
            if ($normalized !== '') {
                $result[] = $normalized;
            }
        }

        return array_values(array_unique($result));
    }

    private function normalizeMode(string $modoTarget): string
    {
        $normalized = mb_strtolower(trim($modoTarget));

        return in_array($normalized, ['glosado', 'reclamado', 'auto'], true) ? $normalized : 'glosado';
    }

    /**
     * @return array{0: string, 1: int}
     */
    private function resolveTarget(int $valorReclamado, int $valorAprobado, int $valorGlosado, string $modoTarget): array
    {
        if ($modoTarget === 'glosado') {
            return ['glosado', max(0, $valorGlosado)];
        }

        if ($modoTarget === 'reclamado') {
            return ['reclamado', max(0, $valorReclamado)];
        }

        if ($valorGlosado > 0 && $valorAprobado === 0) {
            return ['glosado', max(0, $valorGlosado)];
        }

        if ($valorReclamado > 0) {
            return ['reclamado', max(0, $valorReclamado)];
        }

        return ['glosado', max(0, $valorGlosado)];
    }

    private function classifyInvoice(int $valorReclamado, int $valorAprobado, int $valorGlosado): string
    {
        if ($valorGlosado <= 0) {
            return 'SIN_GLOSA';
        }

        if ($valorAprobado <= 0) {
            return 'GLOSA_TOTAL';
        }

        if ($valorAprobado < $valorReclamado) {
            return 'GLOSA_PARCIAL';
        }

        return 'SIN_GLOSA';
    }

    /**
     * @param array<int, array<int, string>> $invoiceRows
     * @param array<int, GlosaRecord> $glosasFactura
     * @return array<int, array<int, string>>
     */
    private function rebuildInvoiceRows(array $invoiceRows, array $glosasFactura, string $clasificacion): array
    {
        if ($clasificacion === 'GLOSA_TOTAL') {
            return $invoiceRows;
        }

        if ($this->shouldPreserveInvoiceExactly($glosasFactura)) {
            return $invoiceRows;
        }

        $indexedRows = [];
        foreach ($invoiceRows as $index => $row) {
            $indexedRows[] = [
                'index' => $index,
                'row' => $row,
                'code' => mb_strtoupper(trim($this->parser->field($row, Furips2Schema::INDEX_CODIGO))),
                'description' => $this->normalizeText($this->parser->field($row, Furips2Schema::INDEX_DESCRIPCION)),
                'value' => $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO)),
                'is_parent' => $this->isParentRow($row),
            ];
        }

        $selected = [];
        $usedIndexes = [];
        $skippedGlosaIndexes = $this->resolveSkippedGlosaIndexes($glosasFactura);

        foreach ($indexedRows as $indexedRow) {
            if ($indexedRow['is_parent'] === true) {
                $selected[] = $indexedRow['row'];
                $usedIndexes[$indexedRow['index']] = true;
            }
        }

        foreach ($glosasFactura as $glosaIndex => $glosa) {
            if (isset($skippedGlosaIndexes[$glosaIndex])) {
                continue;
            }

            $valorGlosado = (int) ($glosa->datosExtra['valor_glosado'] ?? 0);
            if ($valorGlosado <= 0) {
                continue;
            }

            $consecutivoItem = $glosa->datosExtra['consecutivo_item'] ?? null;
            if ($consecutivoItem === -1) {
                continue;
            }

            $candidate = $this->findCandidateRow($indexedRows, $usedIndexes, $glosa);
            if ($candidate === null) {
                continue;
            }

            $usedIndexes[$candidate['index']] = true;

            $valorReclamado = (int) ($glosa->datosExtra['valor_reclamado'] ?? 0);
            if ($valorGlosado > 0 && $valorGlosado < $valorReclamado) {
                $selected[] = $this->createPartialRow($candidate['row'], $valorGlosado);
                continue;
            }

            $selected[] = $candidate['row'];
        }

        usort(
            $selected,
            fn (array $left, array $right): int => $this->sortKey($invoiceRows, $left) <=> $this->sortKey($invoiceRows, $right),
        );

        return $selected;
    }

    /**
     * @param array<int, GlosaRecord> $glosasFactura
     */
    private function shouldPreserveInvoiceExactly(array $glosasFactura): bool
    {
        $glosasConValor = array_values(array_filter(
            $glosasFactura,
            static fn (GlosaRecord $glosa): bool => (int) ($glosa->datosExtra['valor_glosado'] ?? 0) > 0,
        ));

        if ($glosasConValor === []) {
            return false;
        }

        $consecutivos = [];
        foreach ($glosasConValor as $glosa) {
            $consecutivoItem = $glosa->datosExtra['consecutivo_item'] ?? null;
            if (is_int($consecutivoItem)) {
                $consecutivos[] = $consecutivoItem;
            }
        }

        return $consecutivos !== []
            && count(array_filter($consecutivos, static fn (int $value): bool => $value === -1)) === count($consecutivos);
    }

    /**
     * @param array<int, GlosaRecord> $glosasFactura
     * @return array<int, bool>
     */
    private function resolveSkippedGlosaIndexes(array $glosasFactura): array
    {
        $grouped = [];

        foreach ($glosasFactura as $index => $glosa) {
            $groupKey = $this->buildGlosaGroupKey($glosa);
            $valorGlosado = (int) ($glosa->datosExtra['valor_glosado'] ?? 0);
            $valorReclamado = (int) ($glosa->datosExtra['valor_reclamado'] ?? 0);
            $isPartial = $valorGlosado > 0 && $valorGlosado < $valorReclamado;
            $valueKey = $isPartial ? 'partial' : 'exact:' . $valorGlosado;

            $grouped[$groupKey]['has_partial'] = ($grouped[$groupKey]['has_partial'] ?? false) || $isPartial;
            $grouped[$groupKey]['items'][$valueKey][] = [
                'index' => $index,
                'codigo_glosa' => trim($glosa->codigoGlosa),
                'is_partial' => $isPartial,
            ];
        }

        $skipped = [];

        foreach ($grouped as $group) {
            $hasPartial = (bool) ($group['has_partial'] ?? false);
            foreach (($group['items'] ?? []) as $valueKey => $items) {
                if (!str_starts_with((string) $valueKey, 'exact:')) {
                    continue;
                }

                $codeCounts = [];
                foreach ($items as $item) {
                    $code = (string) ($item['codigo_glosa'] ?? '');
                    $codeCounts[$code] = ($codeCounts[$code] ?? 0) + 1;
                }

                $codes = array_keys($codeCounts);
                $non4308Indexes = [];

                foreach ($items as $item) {
                    $code = (string) ($item['codigo_glosa'] ?? '');
                    if ($code !== '4308') {
                        $non4308Indexes[] = (int) $item['index'];
                    }
                }

                if ($hasPartial && in_array('4308', $codes, true) && count(array_diff($codes, ['4308'])) > 0) {
                    foreach ($items as $item) {
                        if (($item['codigo_glosa'] ?? '') === '4308') {
                            $skipped[(int) $item['index']] = true;
                        }
                    }
                }

                $dedupeCodes = array_values(array_intersect($codes, ['3101', '3201']));
                if (count($dedupeCodes) < 2) {
                    continue;
                }

                $allowed = max($codeCounts['3101'] ?? 0, $codeCounts['3201'] ?? 0);
                $kept = 0;
                foreach ($items as $item) {
                    $code = (string) ($item['codigo_glosa'] ?? '');
                    if (!in_array($code, ['3101', '3201'], true)) {
                        continue;
                    }

                    if ($kept < $allowed) {
                        $kept++;
                        continue;
                    }

                    $skipped[(int) $item['index']] = true;
                }
            }
        }

        return $skipped;
    }

    private function buildGlosaGroupKey(GlosaRecord $glosa): string
    {
        return mb_strtoupper(trim((string) ($glosa->datosExtra['codigo_elemento'] ?? '')))
            . '|'
            . $this->normalizeText((string) ($glosa->datosExtra['descripcion_elemento'] ?? ''));
    }

    /**
     * @param array<int, array{index:int,row:array<int,string>,code:string,description:string,value:int,is_parent:bool}> $indexedRows
     * @param array<int, bool> $usedIndexes
     * @return array{index:int,row:array<int,string>,code:string,description:string,value:int,is_parent:bool}|null
     */
    private function findCandidateRow(array $indexedRows, array $usedIndexes, GlosaRecord $glosa): ?array
    {
        $consecutivoItem = $glosa->datosExtra['consecutivo_item'] ?? null;
        if (is_int($consecutivoItem) && $consecutivoItem > 0) {
            $targetIndex = $consecutivoItem - 1;
            foreach ($indexedRows as $indexedRow) {
                if ($indexedRow['index'] === $targetIndex && !isset($usedIndexes[$indexedRow['index']])) {
                    return $indexedRow;
                }
            }
        }

        $codigo = mb_strtoupper(trim((string) ($glosa->datosExtra['codigo_elemento'] ?? '')));
        $descripcion = $this->normalizeText((string) ($glosa->datosExtra['descripcion_elemento'] ?? ''));
        $valorGlosado = (int) ($glosa->datosExtra['valor_glosado'] ?? 0);

        foreach ($indexedRows as $indexedRow) {
            if (isset($usedIndexes[$indexedRow['index']]) || $indexedRow['is_parent'] === true) {
                continue;
            }

            if ($codigo !== '' && $indexedRow['code'] === $codigo) {
                return $indexedRow;
            }
        }

        foreach ($indexedRows as $indexedRow) {
            if (isset($usedIndexes[$indexedRow['index']]) || $indexedRow['is_parent'] === true) {
                continue;
            }

            if ($descripcion !== '' && ($indexedRow['description'] === $descripcion || str_contains($indexedRow['description'], $descripcion))) {
                return $indexedRow;
            }
        }

        foreach ($indexedRows as $indexedRow) {
            if (isset($usedIndexes[$indexedRow['index']]) || $indexedRow['is_parent'] === true) {
                continue;
            }

            if ($valorGlosado > 0 && $indexedRow['value'] >= $valorGlosado) {
                return $indexedRow;
            }
        }

        return null;
    }

    /**
     * @param array<int, string> $row
     * @return array<int, string>
     */
    private function createPartialRow(array $row, int $valorGlosado): array
    {
        $result = $row;
        $valorUnitario = $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_UNITARIO));
        $cantidadOriginal = max(1, $this->toInt($this->parser->field($row, Furips2Schema::INDEX_CANTIDAD)));
        $cantidad = 1;
        $nuevoValorUnitario = $valorGlosado;

        if ($valorUnitario > 0 && $valorGlosado % $valorUnitario === 0) {
            $cantidadCalculada = intdiv($valorGlosado, $valorUnitario);
            if ($cantidadCalculada >= 1 && $cantidadCalculada <= $cantidadOriginal) {
                $cantidad = $cantidadCalculada;
                $nuevoValorUnitario = $valorUnitario;
            }
        }

        $result[Furips2Schema::INDEX_CANTIDAD] = (string) $cantidad;
        $result[Furips2Schema::INDEX_VALOR_UNITARIO] = (string) $nuevoValorUnitario;
        $result[Furips2Schema::INDEX_VALOR_TOTAL] = (string) $valorGlosado;
        $result[Furips2Schema::INDEX_VALOR_RECLAMADO] = (string) $valorGlosado;

        return $result;
    }

    /**
     * @param array<int, string> $row
     */
    private function isParentRow(array $row): bool
    {
        return trim($this->parser->field($row, Furips2Schema::INDEX_TIPO)) === Furips2Schema::PARENT_SERVICE_TYPE
            && $this->toInt($this->parser->field($row, Furips2Schema::INDEX_CANTIDAD)) === 0
            && $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL)) === 0
            && $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO)) === 0;
    }

    /**
     * @param array<int, array<int, string>> $furips2Out
     * @param array<string, array<string, int>> $summary
     * @param array<string, array{tipo_objetivo:string,valor_objetivo:int}> $objetivosPorFactura
     * @return array<string, array<string, int|bool|string>>
     */
    private function buildConciliation(array $furips2Out, array $summary, array $objetivosPorFactura): array
    {
        $sums = [];
        foreach ($furips2Out as $row) {
            $factura = trim($this->parser->field($row, Furips2Schema::INDEX_FACTURA));
            if ($factura === '') {
                continue;
            }

            $sums[$factura] = ($sums[$factura] ?? 0) + $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
        }

        $result = [];
        foreach ($summary as $factura => $values) {
            $objetivo = $objetivosPorFactura[$factura] ?? ['tipo_objetivo' => 'glosado', 'valor_objetivo' => 0];
            $sum = $sums[$factura] ?? 0;
            $result[$factura] = [
                'sum_f2_valor_resultante' => $sum,
                'target_excel_valor_objetivo' => (int) $objetivo['valor_objetivo'],
                'target_tipo' => (string) $objetivo['tipo_objetivo'],
                'target_tipo_f1' => (string) $objetivo['tipo_objetivo'],
                'target_excel_valor_glosado' => (int) ($values['valor_glosado'] ?? 0),
                'target_excel_valor_f1_objetivo' => (int) $objetivo['valor_objetivo'],
                'sum_f2_valor_glosado' => $sum,
                'ok' => $sum === (int) $objetivo['valor_objetivo'],
            ];
        }

        return $result;
    }

    /**
     * @param array<int, array<int, string>> $originalRows
     * @param array<int, array<int, string>> $candidateRows
     * @param array{tipo_objetivo:string,valor_objetivo:int} $objetivo
     * @return array{rows: array<int, array<int, string>>, revertido: bool, diferencia: int, sum_original: int, sum_candidate: int, sum_f2_valor_resultante: int, target_valor_objetivo: int, motivo: string}
     */
    private function applyEconomicGuardrail(string $factura, array $originalRows, array $candidateRows, array $objetivo): array
    {
        $sumOriginal = $this->sumRows($originalRows);
        $sumCandidate = $this->sumRows($candidateRows);
        $targetValue = (int) ($objetivo['valor_objetivo'] ?? 0);
        $difference = $sumCandidate - $targetValue;

        if ($difference === 0) {
            return [
                'rows' => $candidateRows,
                'revertido' => false,
                'diferencia' => 0,
                'sum_original' => $sumOriginal,
                'sum_candidate' => $sumCandidate,
                'sum_f2_valor_resultante' => $sumCandidate,
                'target_valor_objetivo' => $targetValue,
                'motivo' => 'Sin diferencia económica.',
            ];
        }

        return [
            'rows' => $originalRows,
            'revertido' => true,
            'diferencia' => $difference,
            'sum_original' => $sumOriginal,
            'sum_candidate' => $sumCandidate,
            'sum_f2_valor_resultante' => $sumOriginal,
            'target_valor_objetivo' => $targetValue,
            'motivo' => sprintf('Factura %s revertida: suma reconstruida %d no coincide con objetivo %d.', $factura, $sumCandidate, $targetValue),
        ];
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    private function sumRows(array $rows): int
    {
        $sum = 0;
        foreach ($rows as $row) {
            $sum += $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
        }

        return $sum;
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @return array<string, int>
     */
    private function sumSelectedInvoices(array $rows): array
    {
        $result = [];
        foreach ($rows as $row) {
            $factura = trim($this->parser->field($row, Furips2Schema::INDEX_FACTURA));
            if ($factura === '') {
                continue;
            }

            $result[$factura] = ($result[$factura] ?? 0) + $this->toInt($this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO));
        }

        return $result;
    }

    /**
     * @param array<int, array<int, string>> $invoiceRows
     * @param array<int, string> $row
     */
    private function sortKey(array $invoiceRows, array $row): int
    {
        foreach ($invoiceRows as $index => $originalRow) {
            if ($originalRow === $row) {
                return $index;
            }
        }

        return PHP_INT_MAX;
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

    /**
     * @param array<int, array<string, mixed>> $resumenFacturas
     */
    private function writeReportCsv(string $storagePath, array $resumenFacturas): void
    {
        $absolutePath = Storage::disk('local')->path($storagePath);
        $handle = fopen($absolutePath, 'w');
        if ($handle === false) {
            throw new RuntimeException(sprintf('No se pudo crear el reporte de reacondicionamiento: %s', $storagePath));
        }

        fputcsv($handle, [
            'FACTURA',
            'VALOR RECLAMADO',
            'VALOR APROBADO',
            'VALOR GLOSADO',
            '% DE GLOSA',
            'GLOSAS FACTURA',
            'ESTADO',
            'OBSERVACION',
            'TARGET TIPO',
            'TARGET VALOR',
            'SUMA F2 ACTUAL',
            'CLASIFICACION',
        ]);

        foreach ($resumenFacturas as $row) {
            fputcsv($handle, [
                $row['factura'] ?? '',
                $row['valor_reclamado'] ?? 0,
                $row['valor_aprobado'] ?? 0,
                $row['valor_glosado'] ?? 0,
                $row['porcentaje_glosa'] ?? 0,
                $row['glosas_factura'] ?? 0,
                $row['estado'] ?? '',
                $row['observacion'] ?? '',
                $row['tipo_objetivo'] ?? '',
                $row['valor_objetivo'] ?? 0,
                $row['sum_f2_actual'] ?? 0,
                $row['clasificacion'] ?? '',
            ]);
        }

        fclose($handle);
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