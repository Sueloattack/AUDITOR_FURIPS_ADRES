<?php

declare(strict_types=1);

namespace Tests\Unit;

use App\Domain\Excel\Services\AdresExcelReader;
use PHPUnit\Framework\TestCase;

final class AdresExcelReaderTest extends TestCase
{
    public function test_it_reads_adres_glosas_with_offset_headers(): void
    {
        $reader = new AdresExcelReader();

        $glosas = $reader->readGlosas($this->fixturePath('31011_ReporteGlosasReclamPJ.xlsx'), false, 0);

        $this->assertNotEmpty($glosas);
        $this->assertSame('COEX15908', $glosas[0]->factura);
        $this->assertSame(7, $glosas[0]->filaExcel);
        $this->assertSame('Procedimientos', $glosas[0]->datosExtra['tipo_elemento']);
        $this->assertSame(71500, $glosas[0]->datosExtra['valor_reclamado']);

        $glosa2103 = null;
        foreach ($glosas as $glosa) {
            if ($glosa->factura === 'COEX19198' && $glosa->codigoGlosa === '2103') {
                $glosa2103 = $glosa;
                break;
            }
        }

        $this->assertNotNull($glosa2103);
        $this->assertStringContainsString('EXISTE INCONSISTENCIA', $glosa2103->descripcion);
    }

    public function test_it_reads_summary_even_when_default_sheet_name_is_missing(): void
    {
        $reader = new AdresExcelReader();

        $summary = $reader->readInvoiceSummary($this->fixturePath('31011_ReporteGlosasReclamPJ.xlsx'));

        $this->assertCount(1286, $summary);
        $this->assertArrayHasKey('FECR331296', $summary);
        $this->assertSame(34942962, $summary['FECR331296']['valor_glosado']);
        $this->assertSame(34942962, $summary['FECR331296']['valor_reclamado']);
    }

    private function fixturePath(string $fileName): string
    {
        return dirname(__DIR__, 2) . DIRECTORY_SEPARATOR . $fileName;
    }
}