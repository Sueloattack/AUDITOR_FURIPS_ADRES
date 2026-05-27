<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Domain\Audit\Contracts\SurgicalCatalogRepository;
use App\Domain\Audit\Services\Glosa2108ProcedureProcessor;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Glosas\Entities\GlosaRecord;
use PHPUnit\Framework\TestCase;

final class Glosa2108ProcedureProcessorTest extends TestCase
{
    public function test_process_invoice_infers_parent_from_honorario_when_glosa_text_lacks_surgeon_code(): void
    {
        $processor = new Glosa2108ProcedureProcessor(new FuripsCsvParser(), new class implements SurgicalCatalogRepository {
            public function findProcedure(string $codigoSoat): ?array
            {
                return null;
            }

            public function findProcedureBySurgeonCode(string $codigoHonorario): ?array
            {
                return $codigoHonorario === '39004'
                    ? [
                        'codigo_soat' => '13472',
                        'nombre_procedimiento' => 'Osteosintesis en rotula',
                        'grupo_quirurgico' => '6',
                        'codigo_honorario' => '39004',
                    ]
                    : null;
            }

            public function findTariff(string $codigoHonorario, ?int $year = null): ?array
            {
                return $codigoHonorario === '39004'
                    ? [
                        'codigo_honorario' => '39004',
                        'anio_tarifa' => $year ?? 2024,
                        'grupo' => '6',
                        'especialista_50' => '158600',
                        'anestesiologia_50' => '94100',
                    ]
                    : null;
            }

            public function findRenombre(string $codigoHonorario): ?array
            {
                return null;
            }

            public function findGroupCodes(string $grupoQuirurgico): array
            {
                return str_pad($grupoQuirurgico, 2, '0', STR_PAD_LEFT) === '06'
                    ? [
                        ['codigo_honorario' => '39004', 'nombre_completo' => 'Honorarios Cirujano Grupo 06', 'tipo' => 'esp'],
                        ['codigo_honorario' => '39104', 'nombre_completo' => 'Honorarios Anestesiologo Grupo 06', 'tipo' => 'ane'],
                    ]
                    : [];
            }
        });

        $glosa = new GlosaRecord(
            factura: 'FAC2108',
            codigoGlosa: '2108',
            descripcion: 'HONORARIOS QUIRURGICOS NO RECONOCIDOS',
            filaExcel: 10,
            datosExtra: [
                'tipo_elemento' => 'Procedimientos',
                'codigo_elemento' => '39004',
                'descripcion_elemento' => 'HONORARIOS CIRUJANO',
                'valor_glosado' => 158600,
            ],
        );

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FAC2108';
        $furips1Row[3] = '900001';
        $furips1Row[81] = '2024-05-27';

        $furips2Row = ['FAC2108', '900001', '2', '39004', 'HONORARIOS CIRUJANO', '1', '158600', '158600', '158600'];

        $result = $processor->processInvoice([$glosa], [$furips1Row], [$furips2Row]);

        self::assertSame(1, $result['lineas_corregidas']);
        self::assertSame('SUBSANADO_FIRME', $result['resultados_glosa'][0]['estado']);
        self::assertSame('39004', $result['resultados_glosa'][0]['codigo_honorario']);
        self::assertSame('13472', $result['furips2_rows'][0][3]);
        self::assertSame('0', $result['furips2_rows'][0][5]);
        self::assertSame('39004', $result['furips2_rows'][1][3]);
        self::assertStringContainsString('13472 HONORARIOS CIRUJANO GRUPO 06', $result['furips2_rows'][1][4]);
        self::assertSame('39104', $result['furips2_rows'][2][3]);
        self::assertSame('94100', $result['furips2_rows'][2][8]);
        self::assertSame('252700', $result['furips1_rows'][0][96]);
        self::assertSame('252700', $result['furips1_rows'][0][97]);
    }
}