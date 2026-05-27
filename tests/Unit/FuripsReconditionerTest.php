<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Domain\Excel\Services\AdresExcelReader;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Glosas\Entities\GlosaRecord;
use App\Domain\Reconditioning\Services\FuripsReconditioner;
use PHPUnit\Framework\TestCase;
use ReflectionMethod;

final class FuripsReconditionerTest extends TestCase
{
    public function test_rebuild_invoice_rows_keeps_original_invoice_when_all_positive_glosas_use_minus_one_consecutivo(): void
    {
        $service = new FuripsReconditioner(new AdresExcelReader(), new FuripsCsvParser());

        $invoiceRows = [
            ['FAC-1', '900001', '2', 'PADRE01', 'PADRE', '0', '0', '0', '0'],
            ['FAC-1', '900001', '1', 'MED001', 'ITEM ORIGINAL 1', '1', '100', '100', '100'],
            ['FAC-1', '900001', '1', 'MED002', 'ITEM ORIGINAL 2', '1', '80', '80', '80'],
        ];

        $glosasFactura = [
            new GlosaRecord(
                factura: 'FAC-1',
                codigoGlosa: '2108',
                descripcion: 'CASO MENOS UNO',
                filaExcel: 1,
                datosExtra: [
                    'codigo_elemento' => 'MED001',
                    'descripcion_elemento' => 'ITEM ORIGINAL 1',
                    'valor_reclamado' => 100,
                    'valor_glosado' => 100,
                    'consecutivo_item' => -1,
                ],
            ),
        ];

        $method = new ReflectionMethod(FuripsReconditioner::class, 'rebuildInvoiceRows');
        $method->setAccessible(true);

        $result = $method->invoke($service, $invoiceRows, $glosasFactura, 'GLOSA_PARCIAL');

        self::assertSame($invoiceRows, $result);
    }
}