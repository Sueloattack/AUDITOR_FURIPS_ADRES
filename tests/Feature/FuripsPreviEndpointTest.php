<?php

declare(strict_types=1);

namespace Tests\Feature;

use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use Tests\TestCase;
use ZipArchive;

final class FuripsPreviEndpointTest extends TestCase
{
    public function test_previ_endpoint_corrects_supported_reasons_and_generates_zip_and_report(): void
    {
        Storage::fake('local');

        $furips1InvoiceA = array_fill(0, 102, '');
        $furips1InvoiceA[2] = 'COEX10185';
        $furips1InvoiceA[39] = '869501';
        $furips1InvoiceA[41] = '';

        $furips1InvoiceB = array_fill(0, 102, '');
        $furips1InvoiceB[2] = 'COEX37094';
        $furips1InvoiceB[39] = '890380';
        $furips1InvoiceB[41] = '';

        $zipBinary = $this->buildZip([
            'COEX10185_FURIPS1.txt' => implode(',', $furips1InvoiceA) . PHP_EOL,
            'COEX10185_FURIPS2.txt' => 'COEX10185,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
            'COEX37094_FURIPS1.txt' => implode(',', $furips1InvoiceB) . PHP_EOL,
            'COEX37094_FURIPS2.txt' => 'COEX37094,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '26/05/2026 10:13;800209891;Clinica;COEX10185;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El [Código CUPS del procedimiento quirúrgico principal (40)] [869501], no se encuentra dentro de la tabla de referencia CUPS.;',
            '26/05/2026 10:13;800209891;Clinica;COEX37094;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Se prestó servicio UCI (42)] es campo vacío o no permitido.;',
            '26/05/2026 10:13;800209891;Clinica;COEX37098;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Número de registro del médico (96)] es campo vacío o no permitido.;',
        ]) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
        ]);

        $response->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('status', 'completed')
            ->assertJsonPath('result.facturas_en_zip', 2)
            ->assertJsonPath('result.facturas_corregidas', 2)
            ->assertJsonPath('result.motivos_corregidos', 2)
            ->assertJsonPath('result.motivos_omitidos', 1);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');
        $reportPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/reporte_previ_' . $jobId . '.csv');

        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/reporte_previ_' . $jobId . '.csv');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);

        $furips1A = $zip->getFromName('COEX10185_FURIPS1.txt');
        $this->assertNotFalse($furips1A);
        $rowsA = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $furips1A)) ?: [])));
        $this->assertSame('', $rowsA[0][39] ?? null);

        $furips1B = $zip->getFromName('COEX37094_FURIPS1.txt');
        $this->assertNotFalse($furips1B);
        $rowsB = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $furips1B)) ?: [])));
        $this->assertSame('0', $rowsB[0][41] ?? null);
        $zip->close();

        $report = file_get_contents($reportPath);
        $this->assertNotFalse($report);
        $this->assertStringContainsString('corregido', $report);
        $this->assertStringContainsString('omitido', $report);

        $download = $this->get('/api/download/' . $jobId . '/furips_previ_zip');
        $download->assertOk();
        $download->assertHeader('content-disposition', 'attachment; filename=FURIPS_PREVI_corregido_' . $jobId . '.zip');
    }

    /**
     * @param array<string, string> $entries
     */
    private function buildZip(array $entries): string
    {
        $tempPath = tempnam(sys_get_temp_dir(), 'previ_zip_');
        $this->assertNotFalse($tempPath);

        $zip = new ZipArchive();
        $opened = $zip->open($tempPath, ZipArchive::CREATE | ZipArchive::OVERWRITE);
        $this->assertSame(true, $opened);

        foreach ($entries as $name => $contents) {
            $this->assertTrue($zip->addFromString($name, $contents));
        }

        $zip->close();
        $binary = file_get_contents($tempPath);
        @unlink($tempPath);

        $this->assertNotFalse($binary);

        return (string) $binary;
    }
}