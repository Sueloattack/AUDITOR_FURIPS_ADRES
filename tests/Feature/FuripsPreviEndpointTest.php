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
                    'fech_ingre' => '',
                    'hora_ingre' => '',
                    'fech_egre' => '',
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

    public function test_previ_endpoint_fills_discharge_date_and_time_from_fox_using_fech_egre_or_ingreso_fallback(): void
    {
        Storage::fake('local');

        $this->app->instance(MedicalProfessionalLookup::class, new class implements MedicalProfessionalLookup {
            public function findByInvoice(string $invoice, ?string $pedido = null): ?array
            {
                return match ($invoice) {
                    'FECR361783' => [
                        'pedido' => '1234567',
                        'numd_mprof' => '',
                        'numr_mprof' => '',
                        'fech_ingre' => '03/09/2025',
                        'hora_ingre' => '09:52',
                        'fech_egre' => '12/30/1899 00:00:00',
                    ],
                    'FECR364107' => [
                        'pedido' => '1234568',
                        'numd_mprof' => '',
                        'numr_mprof' => '',
                        'fech_ingre' => '20/09/2025',
                        'hora_ingre' => '16:44',
                        'fech_egre' => '25/09/2025',
                    ],
                    default => null,
                };
            }
        });

        $furips1A = array_fill(0, 102, '');
        $furips1A[2] = 'FECR361783';
        $furips1A[3] = '1234567';
        $furips1A[79] = '03/09/2025';
        $furips1A[80] = '09:52';

        $furips1B = array_fill(0, 102, '');
        $furips1B[2] = 'FECR364107';
        $furips1B[3] = '1234568';
        $furips1B[79] = '20/09/2025';
        $furips1B[80] = '16:44';

        $zipBinary = $this->buildZip([
            'FECR361783_FURIPS1.txt' => implode(',', $furips1A) . PHP_EOL,
            'FECR361783_FURIPS2.txt' => 'FECR361783,1234567,2,39143,PROC,1,100,100,100' . PHP_EOL,
            'FECR364107_FURIPS1.txt' => implode(',', $furips1B) . PHP_EOL,
            'FECR364107_FURIPS2.txt' => 'FECR364107,1234568,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '26/05/2026 13:33;800209891;Clinica;FECR361783;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Fecha de egreso (82)] es campo vacío o no permitido.;',
            '26/05/2026 13:36;800209891;Clinica;FECR364107;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Fecha de egreso (82)] es campo vacío o no permitido.;',
        ]) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
        ]);

        $response->assertOk()
            ->assertJsonPath('result.facturas_corregidas', 2)
            ->assertJsonPath('result.motivos_corregidos', 2)
            ->assertJsonPath('result.motivos_omitidos', 0);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);

        $contentsA = $zip->getFromName('FECR361783_FURIPS1.txt');
        $this->assertNotFalse($contentsA);
        $rowsA = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contentsA)) ?: [])));
        $this->assertSame('03/09/2025', $rowsA[0][81] ?? null);
        $this->assertSame('09:52', $rowsA[0][82] ?? null);

        $contentsB = $zip->getFromName('FECR364107_FURIPS1.txt');
        $this->assertNotFalse($contentsB);
        $rowsB = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contentsB)) ?: [])));
        $this->assertSame('25/09/2025', $rowsB[0][81] ?? null);
        $this->assertSame('16:44', $rowsB[0][82] ?? null);

        $zip->close();
    }

    public function test_previ_endpoint_applies_supplemental_fox_fixes_for_touched_invoices(): void
    {
        Storage::fake('local');

        $this->app->instance(MedicalProfessionalLookup::class, new class implements MedicalProfessionalLookup {
            public function findByInvoice(string $invoice, ?string $pedido = null): ?array
            {
                return match ($invoice) {
                    'FECR361783' => [
                        'pedido' => '1171744',
                        'numd_mprof' => '12345678',
                        'numr_mprof' => '',
                        'fech_ingre' => '03/09/2025',
                        'hora_ingre' => '09:52',
                        'fech_egre' => '12/30/1899 00:00:00',
                    ],
                    'FERR2703' => [
                        'pedido' => '1080615',
                        'numd_mprof' => '6476',
                        'numr_mprof' => '',
                        'fech_ingre' => '06/08/2024',
                        'hora_ingre' => '08:16',
                        'fech_egre' => '',
                    ],
                    default => null,
                };
            }
        });

        $furips1A = array_fill(0, 102, '');
        $furips1A[2] = 'FECR361783';
        $furips1A[3] = '1171744';
        $furips1A[79] = '03/09/2025';
        $furips1A[80] = '09:52';
        $furips1A[95] = '';

        $furips1B = array_fill(0, 102, '');
        $furips1B[2] = 'FERR2703';
        $furips1B[3] = '1080615';
        $furips1B[41] = '';
        $furips1B[79] = '06/08/2024';
        $furips1B[80] = '08:16';
        $furips1B[95] = '6476';

        $zipBinary = $this->buildZip([
            'FECR361783_FURIPS1.txt' => implode(',', $furips1A) . PHP_EOL,
            'FECR361783_FURIPS2.txt' => 'FECR361783,1171744,2,39143,PROC,1,100,100,100' . PHP_EOL,
            'FERR2703_FURIPS1.txt' => implode(',', $furips1B) . PHP_EOL,
            'FERR2703_FURIPS2.txt' => 'FERR2703,1080615,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '28/05/2026 12:18;800209891;Clinica;FECR361783;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Fecha de egreso (82)] es campo vacío o no permitido.;',
            '28/05/2026 12:18;800209891;Clinica;FERR2703;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Se prestó servicio UCI (42)] es campo vacío o no permitido.;',
        ]) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
        ]);

        $response->assertOk()
            ->assertJsonPath('result.facturas_corregidas', 2)
            ->assertJsonPath('result.motivos_corregidos', 2)
            ->assertJsonPath('result.motivos_omitidos', 0);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);

        $contentsA = $zip->getFromName('FECR361783_FURIPS1.txt');
        $this->assertNotFalse($contentsA);
        $rowsA = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contentsA)) ?: [])));
        $this->assertSame('03/09/2025', $rowsA[0][81] ?? null);
        $this->assertSame('09:52', $rowsA[0][82] ?? null);
        $this->assertSame('12345678', $rowsA[0][95] ?? null);

        $contentsB = $zip->getFromName('FERR2703_FURIPS1.txt');
        $this->assertNotFalse($contentsB);
        $rowsB = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contentsB)) ?: [])));
        $this->assertSame('0', $rowsB[0][41] ?? null);
        $this->assertSame('06/08/2024', $rowsB[0][81] ?? null);
        $this->assertSame('08:16', $rowsB[0][82] ?? null);

        $zip->close();
    }

    public function test_previ_endpoint_preserves_furips_ingreso_date_when_fox_fallback_is_ambiguous(): void
    {
        Storage::fake('local');

        $this->app->instance(MedicalProfessionalLookup::class, new class implements MedicalProfessionalLookup {
            public function findByInvoice(string $invoice, ?string $pedido = null): ?array
            {
                if ($invoice !== 'FERR2703') {
                    return null;
                }

                return [
                    'pedido' => '1080615',
                    'numd_mprof' => '6476',
                    'numr_mprof' => '',
                    'fech_ingre' => '08/06/2024',
                    'hora_ingre' => '08:16',
                    'fech_egre' => '',
                ];
            }
        });

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FERR2703';
        $furips1[3] = '1080615';
        $furips1[41] = '';
        $furips1[79] = '06/08/2024';
        $furips1[80] = '08:16';

        $zipBinary = $this->buildZip([
            'FERR2703_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FERR2703_FURIPS2.txt' => 'FERR2703,1080615,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '28/05/2026 12:18;800209891;Clinica;FERR2703;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;[Fecha de egreso (82)] es campo vacío o no permitido.;',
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

        $contents = $zip->getFromName('FERR2703_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('06/08/2024', $rows[0][79] ?? null);
        $this->assertSame('06/08/2024', $rows[0][81] ?? null);
        $this->assertSame('08:16', $rows[0][82] ?? null);

        $zip->close();
    }

    public function test_previ_endpoint_replaces_r501_with_r509_for_primary_admission_diagnosis(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FECR365014';
        $furips1[3] = '1172000';
        $furips1[83] = 'R501';

        $zipBinary = $this->buildZip([
            'FECR365014_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FECR365014_FURIPS2.txt' => 'FECR365014,1172000,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '28/05/2026 12:18;800209891;Clinica;FECR365014;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El [Código de diagnóstico principal de ingreso (84)] [R501], no se encuentra dentro de la tabla de referencia CIE10.;',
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

        $contents = $zip->getFromName('FECR365014_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('R509', $rows[0][83] ?? null);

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

    public function test_previ_endpoint_clears_secondary_cups_and_preserves_plain_text_without_csv_quotes(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FECR238036';
        $furips1[7] = 'MARIA';
        $furips1[8] = 'DEL ROSARIO';
        $furips1[37] = '129A02';
        $furips1[39] = '795604';
        $furips1[40] = '890701';

        $zipBinary = $this->buildZip([
            'FECR238036_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FECR238036_FURIPS2.txt' => 'FECR238036,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '27/05/2026 19:14;800209891;Clinica;FECR238036;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El [Código CUPS del procedimiento quirúrgico secundario (41)] [890701], no se encuentra dentro de la tabla de referencia CUPS.;',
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
        $reportPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/reporte_previ_' . $jobId . '.csv');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);
        $contents = $zip->getFromName('FECR238036_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $this->assertStringNotContainsString('"DEL ROSARIO"', (string) $contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('', $rows[0][37] ?? null);
        $this->assertSame('1', $rows[0][38] ?? null);
        $this->assertSame('', $rows[0][39] ?? null);
        $this->assertSame('', $rows[0][40] ?? null);
        $zip->close();

        $report = file_get_contents($reportPath);
        $this->assertNotFalse($report);
        $this->assertStringContainsString('Código CUPS del procedimiento quirúrgico secundario', (string) $report);
        $this->assertStringNotContainsString('CÃ', (string) $report);
    }

    public function test_previ_endpoint_clears_both_cups_fields_when_same_invalid_code_is_duplicated(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FECR369826';
        $furips1[37] = '883522';
        $furips1[38] = '3';
        $furips1[39] = '883522';
        $furips1[40] = '883522';
        $furips1[41] = '0';

        $zipBinary = $this->buildZip([
            'FECR369826_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FECR369826_FURIPS2.txt' => 'FECR369826,1235672,730010082601,PROC,1,100,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '27/05/2026 19:14;800209891;Clinica;FECR369826;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El [Código CUPS del procedimiento quirúrgico principal (40)] [883522], no se encuentra dentro de la tabla de referencia CUPS.;',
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
        $contents = $zip->getFromName('FECR369826_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('', $rows[0][37] ?? null);
        $this->assertSame('1', $rows[0][38] ?? null);
        $this->assertSame('', $rows[0][39] ?? null);
        $this->assertSame('', $rows[0][40] ?? null);
        $this->assertSame('0', $rows[0][41] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_normalizes_full_surgical_block_for_invalid_primary_cups(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'COEX17189';
        $furips1[37] = '890701';
        $furips1[38] = '2';
        $furips1[39] = '873210';
        $furips1[40] = '873208';
        $furips1[41] = '0';
        $furips1[42] = '0';

        $zipBinary = $this->buildZip([
            'COEX17189_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'COEX17189_FURIPS2.txt' => 'COEX17189,1222001,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '27/05/2026 11:57;800209891;Clinica;COEX17189;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El [Código CUPS del procedimiento quirúrgico principal (40)] [873210], no se encuentra dentro de la tabla de referencia CUPS.;',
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
        $contents = $zip->getFromName('COEX17189_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('', $rows[0][37] ?? null);
        $this->assertSame('1', $rows[0][38] ?? null);
        $this->assertSame('', $rows[0][39] ?? null);
        $this->assertSame('', $rows[0][40] ?? null);
        $this->assertSame('0', $rows[0][41] ?? null);
        $this->assertSame('0', $rows[0][42] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_replaces_enie_with_n_for_textual_field_from_validation_detail(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FAC001';
        $furips1[5] = 'MONTAÑA';

        $zipBinary = $this->buildZip([
            'FAC001_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FAC001_FURIPS2.txt' => 'FAC001,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '29/05/2026 09:00;800209891;Clinica;FAC001;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El campo [Primer apellido de la víctima (6)] [MONTAÑA] solo debe contener letras.;',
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
        $contents = $zip->getFromName('FAC001_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('MONTANA', $rows[0][5] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_replaces_mojibake_marker_with_n_for_textual_field(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FAC002';
        $furips1[5] = 'MONTA�A';

        $zipBinary = $this->buildZip([
            'FAC002_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FAC002_FURIPS2.txt' => 'FAC002,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '29/05/2026 09:00;800209891;Clinica;FAC002;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El campo [Primer apellido de la víctima (6)] [MONTA�A] solo debe contener letras.;',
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
        $contents = $zip->getFromName('FAC002_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('MONTANA', $rows[0][5] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_omits_enie_correction_for_non_alphanumeric_field(): void
    {
        Storage::fake('local');

        $furips1 = array_fill(0, 102, '');
        $furips1[2] = 'FAC003';
        $furips1[3] = '123';

        $zipBinary = $this->buildZip([
            'FAC003_FURIPS1.txt' => implode(',', $furips1) . PHP_EOL,
            'FAC003_FURIPS2.txt' => 'FAC003,123,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $csv = implode(PHP_EOL, [
            'FechaRadicacion;NIT;Entidad;NumeroFactura;Validacion;NombreCaja;DetalleValidacion;CodigoUnicoRadicacion',
            '29/05/2026 09:00;800209891;Clinica;FAC003;FACTURA NO EXITOSA;FuRips 1 - FuRips 2;El campo [Número consecutivo de reclamación (4)] [12Ñ3] solo debe contener letras.;',
        ]) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => UploadedFile::fake()->createWithContent('Consolidado.csv', $csv),
        ]);

        $response->assertOk()
            ->assertJsonPath('result.facturas_corregidas', 0)
            ->assertJsonPath('result.motivos_corregidos', 0)
            ->assertJsonPath('result.motivos_omitidos', 1);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $opened = $zip->open($zipPath);
        $this->assertSame(true, $opened);
        $contents = $zip->getFromName('FAC003_FURIPS1.txt');
        $this->assertNotFalse($contents);
        $rows = array_map('str_getcsv', array_values(array_filter(preg_split('/\r\n|\n|\r/', trim((string) $contents)) ?: [])));
        $this->assertSame('123', $rows[0][3] ?? null);
        $zip->close();
    }

    public function test_previ_endpoint_accepts_excel_file_and_corrects_all_new_rules(): void
    {
        Storage::fake('local');

        $f1Line = array_fill(0, 102, '');
        $f1Line[2] = 'FECR387016';
        $f1Line[16] = '001';
        $f1Line[61] = '999';

        $zipBinary = $this->buildZip([
            'FECR387016_FURIPS1.txt' => implode(',', $f1Line) . PHP_EOL,
            'FECR387016_FURIPS2.txt' => 'FECR387016,1,2,39143,PROC,1,100,100,100' . PHP_EOL,
        ]);

        $excelPath = 'C:/Users/GLOSAS/Downloads/Libro1.xlsx';
        $this->assertFileExists($excelPath);

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/previ', [
            'furips_zip' => UploadedFile::fake()->createWithContent('furips.zip', $zipBinary),
            'consolidado_csv' => new UploadedFile($excelPath, 'Libro1.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', null, true),
        ]);

        $response->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('status', 'completed')
            ->assertJsonPath('result.facturas_corregidas', 1)
            ->assertJsonPath('result.motivos_corregidos', 1);

        $jobId = (string) $response->json('job_id');
        $zipPath = Storage::disk('local')->path('jobs/' . $jobId . '/processed/FURIPS_PREVI_corregido_' . $jobId . '.zip');

        $zip = new ZipArchive();
        $this->assertSame(true, $zip->open($zipPath));
        $f1Content = $zip->getFromName('FECR387016_FURIPS1.txt');
        $this->assertNotFalse($f1Content);
        $fields = explode(',', trim((string) $f1Content));
        $this->assertSame('001', $fields[61]);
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