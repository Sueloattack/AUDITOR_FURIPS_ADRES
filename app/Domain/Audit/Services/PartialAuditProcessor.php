<?php

declare(strict_types=1);

namespace App\Domain\Audit\Services;

use App\Domain\Excel\Services\AdresExcelReader;
use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Glosas\Entities\GlosaRecord;
use App\Domain\Jobs\Entities\AuditJob;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

final class PartialAuditProcessor
{
    private const SUPPORTED_CODES = ['2102', '2103', '2108', '2110'];

    public function __construct(
        private readonly AdresExcelReader $excelReader,
        private readonly FuripsCsvParser $parser,
        private readonly Glosa2102Processor $glosa2102Processor,
        private readonly Glosa2103DatesProcessor $glosa2103DatesProcessor,
        private readonly GlosaTypeServiceProcessor $glosaTypeServiceProcessor,
        private readonly Glosa2108ProcedureProcessor $glosa2108ProcedureProcessor,
    ) {
    }

    /**
     * @param callable(string, string): void $logger
     * @return array<string, mixed>
     */
    public function handle(AuditJob $job, callable $logger): array
    {
        $startedAt = microtime(true);
        $logger('--- Iniciando Auditoría Job ' . $job->jobId . ' ---', 'INFO');

        $excelStoragePath = (string) ($job->paths['excel'] ?? '');
        if ($excelStoragePath === '') {
            throw new RuntimeException('El job no tiene Excel asociado.');
        }

        $furips1Input = (string) (($job->reconditionedPaths['furips1'] ?? null) ?: ($job->paths['furips1'] ?? ''));
        $furips2Input = (string) (($job->reconditionedPaths['furips2'] ?? null) ?: ($job->paths['furips2'] ?? ''));

        if ($furips1Input === '' || $furips2Input === '') {
            throw new RuntimeException('El job no tiene planos FURIPS listos para auditar.');
        }

        $excelPath = Storage::disk('local')->path($excelStoragePath);
        $glosasLeidas = $this->excelReader->readGlosas($excelPath, false, 0);
        $facturasObjetivo = array_values(array_filter(array_map(
            static fn (string $factura): string => trim($factura),
            $job->facturasObjetivo,
        )));
        $glosas = array_values(array_filter(
            $glosasLeidas,
            fn (GlosaRecord $glosa): bool => in_array($glosa->codigoGlosa, self::SUPPORTED_CODES, true)
                && ($facturasObjetivo === [] || in_array($glosa->factura, $facturasObjetivo, true)),
        ));
        $procedural2108ByFactura = [];
        foreach ($glosas as $glosa) {
            if ($this->glosa2108ProcedureProcessor->appliesTo($glosa)) {
                $procedural2108ByFactura[$glosa->factura][] = $glosa;
            }
        }
        $glosasOmitidas = count($glosasLeidas) - count($glosas);

        $logger(sprintf('1. Se cargaron %d glosas del Excel.', count($glosasLeidas)), 'INFO');
        $logger(sprintf('2. Glosas soportadas para auditoria: %d', count($glosas)), 'INFO');
        if ($glosasOmitidas > 0) {
            $logger(sprintf('  ℹ Se omitieron %d glosas con códigos no soportados.', $glosasOmitidas), 'INFO');
        }

        $processedDirectory = sprintf('jobs/%s/processed', $job->jobId);
        Storage::disk('local')->makeDirectory($processedDirectory);

        $furips1Output = sprintf('%s/FURIPS1_corregido_%s.txt', $processedDirectory, $job->jobId);
        $furips2Output = sprintf('%s/FURIPS2_corregido_%s.txt', $processedDirectory, $job->jobId);
        $reportOutput = sprintf('%s/reporte_auditoria_%s.csv', $processedDirectory, $job->jobId);

        $furips1Rows = $this->parser->parse(Storage::disk('local')->path($furips1Input), Furips1Schema::COLUMN_COUNT);
        if ($furips1Rows === null) {
            throw new RuntimeException('No se pudo leer FURIPS1 para auditoria.');
        }

        $furips2Rows = $this->parser->parse(Storage::disk('local')->path($furips2Input), Furips2Schema::COLUMN_COUNT);
        if ($furips2Rows === null) {
            throw new RuntimeException('No se pudo leer FURIPS2 para auditoria.');
        }

        $resultadosGlosas = [];
        $errores = [];
        $lineasCorregidas = 0;
        $processedProceduralInvoices = [];
        foreach ($glosas as $glosa) {
            if ($glosa->codigoGlosa === '2102') {
                $processed2102 = $this->glosa2102Processor->process($glosa, $furips1Rows, $furips2Rows);
                $furips1Rows = $processed2102['rows'];
                $resultadosGlosas[] = [
                    'fila_excel' => $glosa->filaExcel,
                    'factura' => $glosa->factura,
                    'codigo_glosa' => $glosa->codigoGlosa,
                    'codigo_padre' => $processed2102['campo_objetivo'],
                    'codigo_honorario' => '',
                    'estado' => $processed2102['estado'],
                    'detalle' => $processed2102['detalle'],
                    'repetida' => false,
                ];

                if ($processed2102['subsanado']) {
                    $lineasCorregidas++;
                }
                continue;
            }

            if ($glosa->codigoGlosa === '2103') {
                $processed2103 = $this->glosa2103DatesProcessor->process($glosa, $furips1Rows);
                $furips1Rows = $processed2103['rows'];
                $resultadosGlosas[] = [
                    'fila_excel' => $glosa->filaExcel,
                    'factura' => $glosa->factura,
                    'codigo_glosa' => $glosa->codigoGlosa,
                    'codigo_padre' => (string) ($processed2103['campo_objetivo'] ?? ''),
                    'codigo_honorario' => '',
                    'estado' => $processed2103['estado'],
                    'detalle' => $processed2103['motivo'],
                    'repetida' => false,
                ];

                if (in_array($processed2103['estado'], ['SUBSANADO', 'SUBSANADO_FIRME', 'SUBSANADO_DEBIL'], true) && $processed2103['fecha_nueva_furips1'] !== null) {
                    $lineasCorregidas++;
                    continue;
                }

                if ($processed2103['estado'] !== 'IGNORAR_FUERA_DE_ALCANCE') {
                    $errores[] = [
                        'factura' => $glosa->factura,
                        'fila_num' => $glosa->filaExcel,
                        'campo' => 'FURIPS1 FECHAS',
                        'valor' => $glosa->codigoGlosa,
                        'mensaje' => $processed2103['motivo'],
                        'severidad' => $processed2103['estado'] === 'REQUIERE_REVISION' ? 'WARN' : 'ERROR',
                    ];
                }

                continue;
            }

            if ($this->glosa2108ProcedureProcessor->appliesTo($glosa)) {
                if (isset($processedProceduralInvoices[$glosa->factura])) {
                    continue;
                }

                $processedProceduralInvoices[$glosa->factura] = true;
                $processed2108 = $this->glosa2108ProcedureProcessor->processInvoice($procedural2108ByFactura[$glosa->factura] ?? [$glosa], $furips1Rows, $furips2Rows);
                $furips1Rows = $processed2108['furips1_rows'];
                $furips2Rows = $processed2108['furips2_rows'];
                $lineasCorregidas += $processed2108['lineas_corregidas'];

                foreach ($processed2108['resultados_glosa'] as $resultadoGlosa) {
                    $resultadosGlosas[] = $resultadoGlosa;
                    if (in_array((string) ($resultadoGlosa['estado'] ?? ''), ['SUBSANADO', 'SUBSANADO_FIRME', 'SUBSANADO_DEBIL'], true)) {
                        continue;
                    }

                    $errores[] = [
                        'factura' => $resultadoGlosa['factura'] ?? $glosa->factura,
                        'fila_num' => $resultadoGlosa['fila_excel'] ?? $glosa->filaExcel,
                        'campo' => 'BLOQUE QUIRURGICO',
                        'valor' => $resultadoGlosa['codigo_glosa'] ?? $glosa->codigoGlosa,
                        'mensaje' => $resultadoGlosa['detalle'] ?? 'No fue posible reconstruir el bloque quirúrgico.',
                        'severidad' => 'WARN',
                    ];
                }

                continue;
            }

            if ($this->glosaTypeServiceProcessor->appliesTo($glosa)) {
                $processedTypeService = $this->glosaTypeServiceProcessor->process($glosa, $furips2Rows);
                $furips2Rows = $processedTypeService['rows'];
                $resultadosGlosas[] = [
                    'fila_excel' => $glosa->filaExcel,
                    'factura' => $glosa->factura,
                    'codigo_glosa' => $glosa->codigoGlosa,
                    'codigo_padre' => $processedTypeService['codigo_elemento'],
                    'codigo_honorario' => '',
                    'estado' => $processedTypeService['estado'],
                    'detalle' => $processedTypeService['detalle'],
                    'repetida' => false,
                ];

                if ($processedTypeService['accion'] === 'CAMBIAR_TIPO') {
                    $lineasCorregidas++;
                }

                if (in_array($processedTypeService['estado'], ['SUBSANADO', 'SUBSANADO_FIRME', 'SUBSANADO_DEBIL'], true)) {
                    continue;
                }

                $errores[] = [
                    'factura' => $glosa->factura,
                    'fila_num' => $glosa->filaExcel,
                    'campo' => 'TIPO SERVICIO',
                    'valor' => $glosa->codigoGlosa,
                    'mensaje' => $processedTypeService['detalle'],
                    'severidad' => in_array($processedTypeService['estado'], ['REQUIERE_REVISION', 'NO_SUBSANABLE_AUTOMATICO'], true) ? 'WARN' : 'ERROR',
                ];

                continue;
            }

            $detalle = sprintf('Motor PHP parcial: la auditoría automática de glosa %s aún no está implementada.', $glosa->codigoGlosa);
            $resultadosGlosas[] = [
                'fila_excel' => $glosa->filaExcel,
                'factura' => $glosa->factura,
                'codigo_glosa' => $glosa->codigoGlosa,
                'codigo_padre' => (string) ($glosa->datosExtra['codigo_elemento'] ?? ''),
                'codigo_honorario' => '',
                'estado' => 'REQUIERE_REVISION',
                'detalle' => $detalle,
                'repetida' => false,
            ];
            $errores[] = [
                'factura' => $glosa->factura,
                'fila_num' => $glosa->filaExcel,
                'campo' => 'Auditoría PHP',
                'valor' => $glosa->codigoGlosa,
                'mensaje' => $detalle,
                'severidad' => 'WARN',
            ];
        }

        $delimF1 = $this->parser->detectDelimiter(Storage::disk('local')->get($furips1Input));
        $delimF2 = $this->parser->detectDelimiter(Storage::disk('local')->get($furips2Input));

        $this->parser->save($furips1Rows, Storage::disk('local')->path($furips1Output), $delimF1);
        $this->parser->save($furips2Rows, Storage::disk('local')->path($furips2Output), $delimF2);

        $this->writeAuditReport($reportOutput, $resultadosGlosas);

        $glosasExitosas = count(array_filter(
            $resultadosGlosas,
            static fn (array $resultado): bool => in_array((string) ($resultado['estado'] ?? ''), ['SUBSANADO', 'SUBSANADO_FIRME', 'SUBSANADO_DEBIL'], true),
        ));
        $glosasNeutras = count(array_filter(
            $resultadosGlosas,
            static fn (array $resultado): bool => (string) ($resultado['estado'] ?? '') === 'IGNORAR_FUERA_DE_ALCANCE',
        ));

        $resumenStats = [
            'facturas_procesadas' => count(array_unique(array_map(static fn (GlosaRecord $glosa): string => $glosa->factura, $glosas))),
            'glosas_analizadas' => count($glosas),
            'glosas_exitosas' => $glosasExitosas,
            'glosas_fallidas' => count($glosas) - $glosasExitosas - $glosasNeutras,
            'lineas_corregidas' => $lineasCorregidas,
            'errores_validacion' => count($errores),
            'advertencias' => 0,
            'archivos_generados' => pathinfo($furips2Output, PATHINFO_BASENAME),
        ];

        $duracionSegundos = round(microtime(true) - $startedAt, 2);
        $duracionHumana = $this->formatDuration($duracionSegundos);
        $resumenStats['duracion_segundos'] = $duracionSegundos;
        $resumenStats['duracion_humana'] = $duracionHumana;

        $logger('  ✓ FURIPS 1 guardado en: ' . Storage::disk('local')->path($furips1Output), 'INFO');
        $logger('  ✓ FURIPS 2 guardado en: ' . Storage::disk('local')->path($furips2Output), 'INFO');
        $logger('  ✓ Reporte auditoría guardado en: ' . Storage::disk('local')->path($reportOutput), 'INFO');
        $logger('=== Este proceso se demoró ' . $duracionHumana . ' ===', 'INFO');
        $logger('=== Auditoría completada. Job ' . $job->jobId . ' ===', 'INFO');

        return [
            'status' => 'completed',
            'furips1_corregido' => $furips1Output,
            'furips2_corregido' => $furips2Output,
            'reporte_excel' => $reportOutput,
            'resumen' => $resumenStats,
            'stats' => $resumenStats,
            'guardrail_economico' => [
                'ok' => true,
                'revertido' => false,
                'facturas_con_diferencia' => 0,
            ],
            'resultados_glosas' => $resultadosGlosas,
            'motor_php_estado' => 'parcial',
            'motor_php_capacidades' => 'orquestacion+salidas+reporte_base+ruta_2103+ruta_2110+ruta_2108_no_quirurgica+ruta_2108_quirurgica_reconstruccion_total',
            'duracion_segundos' => $duracionSegundos,
            'duracion_humana' => $duracionHumana,
        ];
    }

    /**
     * @param array<int, array<string, mixed>> $resultadosGlosas
     */
    private function writeAuditReport(string $storagePath, array $resultadosGlosas): void
    {
        $absolutePath = Storage::disk('local')->path($storagePath);
        $handle = fopen($absolutePath, 'w');
        if ($handle === false) {
            throw new RuntimeException('No se pudo crear el reporte de auditoría.');
        }

        fputcsv($handle, ['Fila Excel', 'Factura', 'Código Glosa', 'Código Padre', 'Código Honorario', 'Estado', 'Detalle', 'Repetida']);
        foreach ($resultadosGlosas as $resultado) {
            fputcsv($handle, [
                $resultado['fila_excel'] ?? '',
                $resultado['factura'] ?? '',
                $resultado['codigo_glosa'] ?? '',
                $resultado['codigo_padre'] ?? '',
                $resultado['codigo_honorario'] ?? '',
                $resultado['estado'] ?? '',
                $resultado['detalle'] ?? '',
                ($resultado['repetida'] ?? false) ? 'Si' : 'No',
            ]);
        }

        fclose($handle);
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