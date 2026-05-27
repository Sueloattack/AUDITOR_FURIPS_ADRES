<?php

declare(strict_types=1);

namespace Tests\Feature;

use App\Domain\Previ\Contracts\IntelligentPreviCorrectionAdvisor;
use App\Domain\Previ\Contracts\MedicalProfessionalLookup;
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

    public function test_previ_endpoint_fills_medical_registration_from_fox_lookup_when_rule_requires_it(): void
    {
        Storage::fake('local');

        $this->app->instance(MedicalProfessionalLookup::class, new class implements MedicalProfessionalLookup {
            public function findByInvoice(string $invoice, ?string $pedido = null): ?array
            {
                if ($invoice !== 'FECR364251') {
                    return null;
                }

                return [
                    'pedido' => '1172225',
                    'numd_mprof' => '65633479',
                    'numr_mprof' => '',
                ];
            }
        });

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FECR364251';
        $furips1[3] = '1172225';
        $furips1[95] = '';

        $zipBinary = $this->buildZip([
            'FECR364251_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FECR364251_FURIPS2.txt' => 'FECR364251,1172225,2,21101,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '26/05/2026 10:13;800209891;Clinica;FECR364251;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Número de registro del médico (96)] es campo vacío o no permitido.;',
        ]) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
        ]);

        $response->assertOk()
            ->assertJsonPath('result.facturas_corregidas', 1)
            ->assertJsonPath('result.motivos_corregidos', 1)
            ->assertJsonPath('result.motivos_omitidos', 0);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);
        $contents = $zip->getFromName('FECR364251_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('65633479', $rows[0][95] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_uses_ai_for_supported_inference_on_other_reason(): void
    {
        Storage::fake('local');

        $this->app->instance(IntelligentPreviCorrectionAdvisor::class, new class implements IntelligentPreviCorrectionAdvisor {
            public function suggest(string $invoice, string $detail, array $furips1Rows, array $furips2Rows, ?string $pdfText = null): ?array
            {
                if ($invoice !== 'FECR295794') {
                    return null;
                }

                return [
                    'target_plane' => 'FURIPS1',
                    'field_index' => 93,
                    'replacement_value' => 'CC',
                    'action_message' => 'Se completo el tipo de documento del medico mediante inferencia segura.',
                    'reason' => 'No fue posible corregir automaticamente.',
                ];
            }
        });

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FECR295794';
        $furips1[93] = '';
        $furips1[94] = '1012345678';

        $zipBinary = $this->buildZip([
            'FECR295794_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FECR295794_FURIPS2.txt' => 'FECR295794,1245001,2,890364,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '26/05/2026 10:13;800209891;Clinica;FECR295794;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Tipo documento del médico (94)] es campo vacío o no permitido.;',
        ]) . PHP_EOL;

        $pdf = UploadedFile::fake()->createWithContent(
            '730010082601_FECR295794_FACTURA.pdf',
            "%PDF-1.4\nBT\n(FECR295794) Tj\nET\n"
        );

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
            'facturas_pdf' => [$pdf],
        ]);

        $response->assertOk()
            ->assertJsonPath('result.facturas_corregidas', 1)
            ->assertJsonPath('result.motivos_corregidos', 1)
            ->assertJsonPath('result.motivos_omitidos', 0);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);
        $contents = $zip->getFromName('FECR295794_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('CC', $rows[0][93] ?? null);
        $zip->close();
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