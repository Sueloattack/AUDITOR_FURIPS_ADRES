<?php

declare(strict_types=1);

namespace Tests\Feature;

use App\Domain\Audit\Contracts\SurgicalCatalogRepository;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use Tests\TestCase;

final class UploadJobEndpointsTest extends TestCase
{
    public function test_upload_endpoint_creates_a_persistent_job_with_expected_contract(): void
    {
        Storage::fake('local');

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', 'uno,dos,tres'),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', 'uno,dos,tres'),
            'excel' => UploadedFile::fake()->create('glosas.xlsx', 32, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
            'facturas_pdf' => [
                UploadedFile::fake()->create('Factura Uno.pdf', 20, 'application/pdf'),
                UploadedFile::fake()->create('Factura Dos.pdf', 20, 'application/pdf'),
            ],
            'facturas_objetivo' => "coex123\nCOEX456; coex123",
        ]);

        $response->assertOk()->assertJson([
            'ok' => true,
            'facturas_objetivo_count' => 2,
            'facturas_objetivo' => ['COEX123', 'COEX456'],
        ]);

        $jobId = (string) $response->json('job_id');

        Storage::disk('local')->assertExists(sprintf('jobs/%s/uploads/furips1_%s.txt', $jobId, $jobId));
        Storage::disk('local')->assertExists(sprintf('jobs/%s/uploads/furips2_%s.txt', $jobId, $jobId));
        Storage::disk('local')->assertExists(sprintf('jobs/%s/uploads/excel_%s.xlsx', $jobId, $jobId));
        Storage::disk('local')->assertExists(sprintf('jobs/records/%s.json', $jobId));

        $this->getJson('/api/jobs')
            ->assertOk()
            ->assertJsonFragment([
                'job_id' => $jobId,
                'status' => 'uploaded',
                'log_count' => 0,
            ]);

        $this->getJson('/api/jobs/' . $jobId)
            ->assertOk()
            ->assertJson([
                'job_id' => $jobId,
                'status' => 'uploaded',
                'invoice_file_count' => 2,
                'facturas_objetivo_count' => 2,
            ])
            ->assertJsonPath('rutas.furips1', sprintf('furips1_%s.txt', $jobId))
            ->assertJsonPath('rutas.furips2', sprintf('furips2_%s.txt', $jobId))
            ->assertJsonPath('rutas.excel', sprintf('excel_%s.xlsx', $jobId));
    }

    public function test_show_job_returns_not_found_for_unknown_identifier(): void
    {
        Storage::fake('local');

        $this->getJson('/api/jobs/inexistente')
            ->assertNotFound()
            ->assertJson([
                'ok' => false,
                'error' => 'Job no encontrado',
            ]);
    }

    public function test_download_endpoint_returns_original_uploaded_file(): void
    {
        Storage::fake('local');

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', 'contenido-f1'),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', 'contenido-f2'),
            'excel' => UploadedFile::fake()->create('glosas.xlsx', 32, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
        ]);

        $jobId = (string) $response->json('job_id');

        $download = $this->get('/api/download/' . $jobId . '/furips1_upload');

        $download->assertOk();
        $download->assertHeader('content-disposition', 'attachment; filename=FURIPS1_original_' . $jobId . '.txt');
    }

    public function test_reconditioning_endpoint_generates_processed_outputs_and_marks_job_as_reconditioned(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FECR331296';
        $furips1Row[3] = '123456';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Row = ['FECR331296', '123456', '2', '39143', 'CONSULTA', '1', '100', '100', '100'];
        $furips2Content = implode(',', $furips2Row) . PHP_EOL;

        $excelContent = file_get_contents(base_path('31011_ReporteGlosasReclamPJ.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $response = $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['FECR331296'],
        ]);

        $response->assertOk()
            ->assertJson([
                'ok' => true,
                'job_id' => $jobId,
                'status' => 'reacondicionado',
            ])
            ->assertJsonPath('result.resumen_control.modo_target', 'glosado')
            ->assertJsonPath('result.resumen_control.facturas_a_manejar', 1)
            ->assertJsonPath('result.resumen_control.motor_php_estado', 'parcial')
            ->assertJsonPath('result.resumen_facturas.0.factura', 'FECR331296')
            ->assertJsonPath('result.resumen_facturas.0.valor_objetivo', 34942962);

        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/FURIPS1_reacondicionado_' . $jobId . '.txt');
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/FURIPS2_reacondicionado_' . $jobId . '.txt');
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/reporte_reacondicionamiento_' . $jobId . '.csv');

        $details = $this->getJson('/api/jobs/' . $jobId);
        $details->assertOk()
            ->assertJsonPath('status', 'reacondicionado')
            ->assertJsonPath('rutas_reacondicionadas.furips1', 'FURIPS1_reacondicionado_' . $jobId . '.txt')
            ->assertJsonPath('rutas_reacondicionadas.furips2', 'FURIPS2_reacondicionado_' . $jobId . '.txt');

        $download = $this->get('/api/download/' . $jobId . '/furips1_reac');
        $download->assertOk();
        $download->assertHeader('content-disposition', 'attachment; filename=FURIPS1_final_' . $jobId . '.txt');

        $progress = $this->get('/api/progress/' . $jobId);
        $progress->assertOk();
        $progress->assertHeader('content-type', 'text/event-stream; charset=utf-8');
        $streamedContent = $progress->streamedContent();
        $this->assertStringContainsString('"status":"reacondicionado"', $streamedContent);
        $this->assertStringContainsString('"done":true', $streamedContent);
    }

    public function test_reconditioning_partial_invoice_keeps_only_glosa_matching_furips2_lines(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'COEX20553';
        $furips1Row[3] = '900001';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Rows = [
            ['COEX20553', '900001', '1', '00011699-02', 'KETOPROFENO GEL TUBO COLAPSIBLE DE ALUMINIO POR 60G. EN CAJA', '1', '15800', '15800', '15800'],
            ['COEX20553', '900001', '2', '39143', 'CONSULTA AMBULATORIA DE MEDICINA ESPECIALIZADA', '1', '75400', '75400', '75400'],
        ];
        $furips2Content = '';
        foreach ($furips2Rows as $row) {
            $furips2Content .= implode(',', $row) . PHP_EOL;
        }

        $excelContent = file_get_contents(base_path('testjuanito2.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $response = $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['COEX20553'],
        ]);

        $response->assertOk()
            ->assertJsonPath('result.resumen_control.facturas_a_manejar', 1)
            ->assertJsonPath('result.resumen_facturas.0.clasificacion', 'GLOSA_PARCIAL')
            ->assertJsonPath('result.conciliacion_f2.COEX20553.sum_f2_valor_resultante', 15800)
            ->assertJsonPath('result.conciliacion_f2.COEX20553.ok', true);

        $furips2Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS2_reacondicionado_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips2Output) ?: [])));

        $this->assertCount(1, $rows);
        $this->assertStringContainsString('COEX20553,900001,1,00011699-02', $rows[0]);
        $this->assertStringNotContainsString('39143', $rows[0]);
    }

    public function test_reconditioning_guardrail_reverts_invoice_when_rebuilt_sum_breaks_target(): void
    {
        Storage::fake('local');
        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FECR342944';
        $furips1Row[3] = '342944';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Rows = [
            ['FECR342944', '342944', '2', '39143', 'CONSULTA AMBULATORIA DE MEDICINA ESPECIALIZADA', '1', '73500', '73500', '73500'],
            ['FECR342944', '342944', '1', 'X30000', 'LINEA COMPLEMENTARIA 30000', '1', '30000', '30000', '30000'],
            ['FECR342944', '342944', '1', 'X20000', 'LINEA COMPLEMENTARIA 20000', '1', '20000', '20000', '20000'],
        ];
        $furips2Content = '';
        foreach ($furips2Rows as $row) {
            $furips2Content .= implode(',', $row) . PHP_EOL;
        }

        $excelContent = file_get_contents(base_path('testjuanito2.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $response = $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['FECR342944'],
        ]);

        $response->assertOk()
            ->assertJsonPath('result.guardrail_economico.ok', false)
            ->assertJsonPath('result.guardrail_economico.revertido', true)
            ->assertJsonPath('result.guardrail_economico.facturas_revertidas', 1)
            ->assertJsonPath('result.conciliacion_f2.FECR342944.revertido', true)
            ->assertJsonPath('result.conciliacion_f2.FECR342944.sum_f2_valor_resultante', 123500)
            ->assertJsonPath('result.conciliacion_f2.FECR342944.target_excel_valor_objetivo', 123500)
            ->assertJsonPath('result.conciliacion_f2.FECR342944.ok', true);

        $furips2Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS2_reacondicionado_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips2Output) ?: [])));
        $this->assertCount(3, $rows);
        $row0 = str_getcsv($rows[0]);
        $row1 = str_getcsv($rows[1]);
        $row2 = str_getcsv($rows[2]);
        $this->assertSame(['FECR342944', '342944', '2', '39143', 'CONSULTA AMBULATORIA DE MEDICINA ESPECIALIZADA', '1', '73500', '73500', '73500'], $row0);
        $this->assertSame(['FECR342944', '342944', '1', 'X30000', 'LINEA COMPLEMENTARIA 30000', '1', '30000', '30000', '30000'], $row1);
        $this->assertSame(['FECR342944', '342944', '1', 'X20000', 'LINEA COMPLEMENTARIA 20000', '1', '20000', '20000', '20000'], $row2);

        $furips1Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS1_reacondicionado_' . $jobId . '.txt');
        $furips1Rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips1Output) ?: [])));
        $this->assertCount(1, $furips1Rows);
        $furips1Columns = str_getcsv($furips1Rows[0]);
        $this->assertSame('123500', $furips1Columns[96] ?? null);
        $this->assertSame('123500', $furips1Columns[97] ?? null);
    }

    public function test_validation_endpoint_persists_job_result_and_report_for_invalid_planes(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[1] = '9';
        $furips1Row[2] = 'FAC001';
        $furips1Row[3] = '123';
        $furips1Row[9] = 'CC';
        $furips1Row[13] = 'M';
        $furips1Row[19] = '01';
        $furips1Row[27] = '1';
        $furips1Row[41] = '1';
        $furips1Row[42] = '0';
        $furips1Row[96] = '100';
        $furips1Row[97] = '100';
        $furips1Row[98] = '0';
        $furips1Row[99] = '0';
        $furips1Row[100] = '1';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Row = ['FAC001', '999', '1', 'ABC123', 'ITEM MEDICO', '1', '50', '50', '60'];
        $furips2Content = implode(',', $furips2Row) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/validar', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
        ]);

        $response->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('status', 'validated')
            ->assertJsonPath('result.status', 'completed');

        $jobId = (string) $response->json('job_id');

        $this->assertGreaterThan(0, (int) $response->json('result.errors'));
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/reporte_validacion_' . $jobId . '.csv');

        $jobDetails = $this->getJson('/api/jobs/' . $jobId);
        $jobDetails->assertOk()
            ->assertJsonPath('status', 'validated')
            ->assertJsonPath('result.reporte_validacion', 'jobs/' . $jobId . '/processed/reporte_validacion_' . $jobId . '.csv');

        $download = $this->get('/api/download/' . $jobId . '/validation_report');
        $download->assertOk();
        $download->assertHeader('content-disposition', 'attachment; filename=reporte_validacion_' . $jobId . '.csv');

        $progress = $this->get('/api/progress/' . $jobId);
        $progress->assertOk();
        $this->assertStringContainsString('"status":"validated"', $progress->streamedContent());
    }

    public function test_validation_endpoint_reports_pdf_coverage_gaps_when_support_files_do_not_match_all_invoices(): void
    {
        Storage::fake('local');

        $furips1RowA = array_fill(0, 102, '');
        $furips1RowA[2] = 'FAC001';
        $furips1RowA[3] = '1001';
        $furips1RowA[9] = 'CC';
        $furips1RowA[13] = 'M';
        $furips1RowA[96] = '100';
        $furips1RowA[97] = '100';
        $furips1RowA[100] = '1';

        $furips1RowB = array_fill(0, 102, '');
        $furips1RowB[2] = 'FAC002';
        $furips1RowB[3] = '1002';
        $furips1RowB[9] = 'CC';
        $furips1RowB[13] = 'F';
        $furips1RowB[96] = '80';
        $furips1RowB[97] = '80';
        $furips1RowB[100] = '1';

        $furips1Content = implode(',', $furips1RowA) . PHP_EOL . implode(',', $furips1RowB) . PHP_EOL;
        $furips2Content = implode(',', ['FAC001', '1001', '1', 'MED001', 'ITEM 1', '1', '100', '100', '100']) . PHP_EOL
            . implode(',', ['FAC002', '1002', '1', 'MED002', 'ITEM 2', '1', '80', '80', '80']) . PHP_EOL;

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/validar', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'facturas_pdf' => [
                UploadedFile::fake()->create('FAC001 soporte.pdf', 20, 'application/pdf'),
                UploadedFile::fake()->create('sin factura.pdf', 20, 'application/pdf'),
            ],
        ]);

        $response->assertOk()
            ->assertJsonPath('result.pdf_files_received', 2)
            ->assertJsonPath('result.pdf_facturas_cubiertas', 1)
            ->assertJsonPath('result.warnings', 2);

        $findings = $response->json('result.findings', []);
        $this->assertTrue(collect($findings)->contains(fn (array $finding): bool => ($finding['rule_id'] ?? '') === 'P01' && ($finding['factura'] ?? '') === 'FAC002'));
        $this->assertTrue(collect($findings)->contains(fn (array $finding): bool => ($finding['rule_id'] ?? '') === 'P02'));
    }

    public function test_validation_endpoint_can_infer_invoice_from_pdf_text_when_filename_does_not_match(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FAC002';
        $furips1Row[3] = '1002';
        $furips1Row[9] = 'CC';
        $furips1Row[13] = 'F';
        $furips1Row[96] = '80';
        $furips1Row[97] = '80';
        $furips1Row[100] = '1';

        $furips1Content = implode(',', $furips1Row) . PHP_EOL;
        $furips2Content = implode(',', ['FAC002', '1002', '1', 'MED002', 'ITEM 2', '1', '80', '80', '80']) . PHP_EOL;
        $pdfContent = implode("\n", [
            '%PDF-1.4',
            '1 0 obj',
            '<< /Type /Catalog /Pages 2 0 R >>',
            'endobj',
            '2 0 obj',
            '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            'endobj',
            '3 0 obj',
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents 4 0 R >>',
            'endobj',
            '4 0 obj',
            '<< /Length 33 >>',
            'stream',
            'BT (FACTURA FAC002) Tj ET',
            'endstream',
            'endobj',
            'xref',
            '0 5',
            '0000000000 65535 f ',
            'trailer',
            '<< /Root 1 0 R /Size 5 >>',
            'startxref',
            '0',
            '%%EOF',
        ]);

        $response = $this->withHeaders(['Accept' => 'application/json'])->post('/api/validar', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'facturas_pdf' => [
                UploadedFile::fake()->createWithContent('sin_factura.pdf', $pdfContent),
            ],
        ]);

        $response->assertOk()
            ->assertJsonPath('result.pdf_files_received', 1)
            ->assertJsonPath('result.pdf_facturas_cubiertas', 1)
            ->assertJsonPath('result.pdf_facturas_cubiertas_por_texto', 1);

        $findings = $response->json('result.findings', []);
        $this->assertFalse(collect($findings)->contains(fn (array $finding): bool => in_array(($finding['rule_id'] ?? ''), ['P01', 'P02'], true)));
    }

    public function test_process_endpoint_generates_completed_job_outputs_after_reconditioning(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'COEX20553';
        $furips1Row[3] = '900001';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Rows = [
            ['COEX20553', '900001', '1', '00011699-02', 'KETOPROFENO GEL TUBO COLAPSIBLE DE ALUMINIO POR 60G. EN CAJA', '1', '15800', '15800', '15800'],
            ['COEX20553', '900001', '2', '39143', 'CONSULTA AMBULATORIA DE MEDICINA ESPECIALIZADA', '1', '75400', '75400', '75400'],
        ];
        $furips2Content = '';
        foreach ($furips2Rows as $row) {
            $furips2Content .= implode(',', $row) . PHP_EOL;
        }

        $excelContent = file_get_contents(base_path('testjuanito2.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['COEX20553'],
        ])->assertOk();

        $processResponse = $this->postJson('/api/process/' . $jobId);
        $processResponse->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('status', 'completed')
            ->assertJsonPath('result.status', 'completed')
            ->assertJsonPath('result.motor_php_estado', 'parcial');

        $this->assertSame(
            (int) $processResponse->json('result.resumen.glosas_analizadas'),
            count($processResponse->json('result.resultados_glosas', [])),
        );

        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/FURIPS1_corregido_' . $jobId . '.txt');
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/FURIPS2_corregido_' . $jobId . '.txt');
        Storage::disk('local')->assertExists('jobs/' . $jobId . '/processed/reporte_auditoria_' . $jobId . '.csv');

        $jobDetails = $this->getJson('/api/jobs/' . $jobId);
        $jobDetails->assertOk()
            ->assertJsonPath('status', 'completed')
            ->assertJsonPath('result.furips2_corregido', 'jobs/' . $jobId . '/processed/FURIPS2_corregido_' . $jobId . '.txt');

        $download = $this->get('/api/download/' . $jobId . '/furips2');
        $download->assertOk();
        $download->assertHeader('content-disposition', 'attachment; filename=FURIPS2_corregido_final_' . $jobId . '.txt');
    }

    public function test_process_endpoint_applies_2103_ingreso_correction_to_furips1(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'COEX23479';
        $furips1Row[3] = '23479';
        $furips1Row[79] = '01/01/2025';
        $furips1Row[81] = '02/01/2025';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Row = ['COEX23479', '23479', '1', 'ABC001', 'SERVICIO BASE', '1', '89600', '89600', '89600'];
        $furips2Content = implode(',', $furips2Row) . PHP_EOL;

        $excelContent = file_get_contents(base_path('31011_ReporteGlosasReclamPJ.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['COEX23479'],
        ])->assertOk();

        $processResponse = $this->postJson('/api/process/' . $jobId);
        $processResponse->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('status', 'completed')
            ->assertJsonPath('result.resultados_glosas.0.factura', 'COEX23479')
            ->assertJsonPath('result.resultados_glosas.0.codigo_glosa', '2103')
            ->assertJsonPath('result.resultados_glosas.0.estado', 'SUBSANADO_FIRME')
            ->assertJsonPath('result.resumen.glosas_exitosas', 1)
            ->assertJsonPath('result.resumen.lineas_corregidas', 1);

        $furips1Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS1_corregido_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips1Output) ?: [])));
        $this->assertCount(1, $rows);

        $columns = str_getcsv($rows[0]);
        $this->assertSame('22/04/2025', $columns[79] ?? null);
        $this->assertSame('02/01/2025', $columns[81] ?? null);
    }

    public function test_process_endpoint_applies_2110_type_service_correction_to_furips2(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'COEX20538';
        $furips1Row[3] = '20538';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Row = ['COEX20538', '20538', '5', 'ITEM2110', 'CONSULTA AMBULATORIA DE MEDICINA ESPECIA', '1', '75400', '75400', '75400'];
        $furips2Content = implode(',', $furips2Row) . PHP_EOL;

        $excelContent = file_get_contents(base_path('31011_ReporteGlosasReclamPJ.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['COEX20538'],
        ])->assertOk();

        $processResponse = $this->postJson('/api/process/' . $jobId);
        $processResponse->assertOk()->assertJsonPath('ok', true);

        $resultados = $processResponse->json('result.resultados_glosas', []);
        $resultado2110 = collect($resultados)->first(fn (array $item): bool => ($item['factura'] ?? '') === 'COEX20538' && ($item['codigo_glosa'] ?? '') === '2110');

        $this->assertIsArray($resultado2110);
        $this->assertSame('SUBSANADO_FIRME', $resultado2110['estado'] ?? null);
        $this->assertStringContainsString('Cambiar tipo de servicio de 5 a 2', (string) ($resultado2110['detalle'] ?? ''));

        $furips2Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS2_corregido_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips2Output) ?: [])));
        $this->assertCount(1, $rows);

        $columns = str_getcsv($rows[0]);
        $this->assertSame('2', $columns[2] ?? null);
        $this->assertSame('CONSULTA AMBULATORIA DE MEDICINA ESPECIA', $columns[4] ?? null);
    }

    public function test_process_endpoint_applies_2108_non_surgical_type_correction_to_furips2(): void
    {
        Storage::fake('local');

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FECR337156';
        $furips1Row[3] = '337156';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Row = ['FECR337156', '337156', '6', '20125451-06', 'NODOLPLUS', '1', '39000', '39000', '39000'];
        $furips2Content = implode(',', $furips2Row) . PHP_EOL;

        $excelContent = file_get_contents(base_path('31011_ReporteGlosasReclamPJ.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['FECR337156'],
        ])->assertOk();

        $processResponse = $this->postJson('/api/process/' . $jobId);
        $processResponse->assertOk()->assertJsonPath('ok', true);

        $resultados = $processResponse->json('result.resultados_glosas', []);
        $resultado2108 = collect($resultados)->first(fn (array $item): bool => ($item['factura'] ?? '') === 'FECR337156' && ($item['codigo_glosa'] ?? '') === '2108');

        $this->assertIsArray($resultado2108);
        $this->assertSame('SUBSANADO_FIRME', $resultado2108['estado'] ?? null);
        $this->assertStringContainsString('2108 no quirurgica resuelta como cambio de tipo 6 -> 1', (string) ($resultado2108['detalle'] ?? ''));

        $furips2Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS2_corregido_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips2Output) ?: [])));
        $this->assertCount(1, $rows);

        $columns = str_getcsv($rows[0]);
        $this->assertSame('1', $columns[2] ?? null);
        $this->assertSame('20125451-06', $columns[3] ?? null);
    }

    public function test_process_endpoint_rebuilds_full_2108_surgical_blocks_and_updates_furips1_totals(): void
    {
        Storage::fake('local');

        $this->app->instance(SurgicalCatalogRepository::class, new class implements SurgicalCatalogRepository {
            public function findProcedure(string $codigoSoat): ?array
            {
                return match ($codigoSoat) {
                    '13472' => [
                        'codigo_soat' => '13472',
                        'nombre_procedimiento' => 'Osteosíntesis en rótula',
                        'grupo_quirurgico' => '6',
                        'codigo_honorario' => '39004',
                    ],
                    '13471' => [
                        'codigo_soat' => '13471',
                        'nombre_procedimiento' => 'Osteosíntesis en fémur (cuello, intertrocantérica, supracondilea)',
                        'grupo_quirurgico' => '13',
                        'codigo_honorario' => '39011',
                    ],
                    default => null,
                };
            }

            public function findProcedureBySurgeonCode(string $codigoHonorario): ?array
            {
                return match ($codigoHonorario) {
                    '39004' => $this->findProcedure('13472'),
                    '39011' => $this->findProcedure('13471'),
                    default => null,
                };
            }

            public function findTariff(string $codigoHonorario, ?int $year = null): ?array
            {
                return match ($codigoHonorario) {
                    '39004' => [
                        'codigo_honorario' => '39004',
                        'anio_tarifa' => $year ?? 2024,
                        'grupo' => '6',
                        'especialista_100' => '317220',
                        'especialista_75' => '237900',
                        'especialista_50' => '158600',
                        'anestesiologia_100' => '188260',
                        'anestesiologia_75' => '141200',
                        'anestesiologia_50' => '94100',
                        'ayudantia_100' => '82840',
                        'ayudantia_75' => '62100',
                        'ayudantia_50' => '41400',
                        'derechos_sala_100' => '624560',
                        'derechos_sala_75' => '468400',
                        'materiales_100' => '176500',
                        'materiales_75' => '132400',
                    ],
                    '39011' => [
                        'codigo_honorario' => '39011',
                        'anio_tarifa' => $year ?? 2024,
                        'grupo' => '13',
                        'especialista_100' => '886710',
                        'especialista_75' => '665000',
                        'especialista_50' => '443400',
                        'anestesiologia_100' => '525250',
                        'anestesiologia_75' => '393900',
                        'anestesiologia_50' => '262600',
                        'ayudantia_100' => '254630',
                        'ayudantia_75' => '191000',
                        'ayudantia_50' => '127300',
                        'derechos_sala_100' => '1368660',
                        'derechos_sala_75' => '1026500',
                        'materiales_100' => '649030',
                        'materiales_75' => '486800',
                    ],
                    default => null,
                };
            }

            public function findRenombre(string $codigoHonorario): ?array
            {
                $map = [
                    '39004' => ['codigo_honorario' => '39004', 'nombre_completo' => 'Honorarios Cirujano Grupo 06', 'tipo' => 'esp'],
                    '39104' => ['codigo_honorario' => '39104', 'nombre_completo' => 'Honorarios Anestesiólogo Grupo 06', 'tipo' => 'ane'],
                    '39117' => ['codigo_honorario' => '39117', 'nombre_completo' => 'Honorarios Ayudantía Quirúrgica Grupo 06', 'tipo' => 'ayu'],
                    '39208' => ['codigo_honorario' => '39208', 'nombre_completo' => 'Derechos de Sala de Cirugía Grupo 06', 'tipo' => 'sal'],
                    '39302' => ['codigo_honorario' => '39302', 'nombre_completo' => 'Materiales de sutura y curación Grupo 06', 'tipo' => 'mat'],
                    '39011' => ['codigo_honorario' => '39011', 'nombre_completo' => 'Honorarios Cirujano Grupo 13', 'tipo' => 'esp'],
                    '39111' => ['codigo_honorario' => '39111', 'nombre_completo' => 'Honorarios Anestesiólogo Grupo 13', 'tipo' => 'ane'],
                    '39124' => ['codigo_honorario' => '39124', 'nombre_completo' => 'Honorarios Ayudantía Quirúrgica Grupo 13', 'tipo' => 'ayu'],
                    '39215' => ['codigo_honorario' => '39215', 'nombre_completo' => 'Derechos de Sala de Cirugía Grupo 13', 'tipo' => 'sal'],
                    '39304' => ['codigo_honorario' => '39304', 'nombre_completo' => 'Materiales de sutura y curación Grupo 13', 'tipo' => 'mat'],
                ];

                return $map[$codigoHonorario] ?? null;
            }

            public function findGroupCodes(string $grupoQuirurgico): array
            {
                return match (str_pad($grupoQuirurgico, 2, '0', STR_PAD_LEFT)) {
                    '06' => [
                        ['codigo_honorario' => '39004', 'nombre_completo' => 'Honorarios Cirujano Grupo 06', 'tipo' => 'esp'],
                        ['codigo_honorario' => '39104', 'nombre_completo' => 'Honorarios Anestesiólogo Grupo 06', 'tipo' => 'ane'],
                        ['codigo_honorario' => '39117', 'nombre_completo' => 'Honorarios Ayudantía Quirúrgica Grupo 06', 'tipo' => 'ayu'],
                        ['codigo_honorario' => '39208', 'nombre_completo' => 'Derechos de Sala de Cirugía Grupo 06', 'tipo' => 'sal'],
                        ['codigo_honorario' => '39302', 'nombre_completo' => 'Materiales de sutura y curación Grupo 06', 'tipo' => 'mat'],
                    ],
                    '13' => [
                        ['codigo_honorario' => '39011', 'nombre_completo' => 'Honorarios Cirujano Grupo 13', 'tipo' => 'esp'],
                        ['codigo_honorario' => '39111', 'nombre_completo' => 'Honorarios Anestesiólogo Grupo 13', 'tipo' => 'ane'],
                        ['codigo_honorario' => '39124', 'nombre_completo' => 'Honorarios Ayudantía Quirúrgica Grupo 13', 'tipo' => 'ayu'],
                        ['codigo_honorario' => '39215', 'nombre_completo' => 'Derechos de Sala de Cirugía Grupo 13', 'tipo' => 'sal'],
                        ['codigo_honorario' => '39304', 'nombre_completo' => 'Materiales de sutura y curación Grupo 13', 'tipo' => 'mat'],
                    ],
                    default => [],
                };
            }
        });

        $furips1Row = array_fill(0, 102, '');
        $furips1Row[2] = 'FECR277821';
        $furips1Row[3] = '277821';
        $furips1Row[81] = '2024-05-27';
        $furips1Content = implode(',', $furips1Row) . PHP_EOL;

        $furips2Rows = [
            ['FECR277821', '277821', '2', '13472', 'OSTEOSINTESIS EN ROTULA', '1', '158600', '158600', '158600'],
            ['FECR277821', '277821', '2', '13471', 'OSTEOSINTESIS EN FEMUR', '1', '886700', '886700', '886700'],
        ];
        $furips2Content = '';
        foreach ($furips2Rows as $row) {
            $furips2Content .= implode(',', $row) . PHP_EOL;
        }

        $excelContent = file_get_contents(base_path('testjuanito2.xlsx'));
        $this->assertNotFalse($excelContent);

        $uploadResponse = $this->withHeaders(['Accept' => 'application/json'])->post('/api/upload', [
            'furips1' => UploadedFile::fake()->createWithContent('furips1.txt', $furips1Content),
            'furips2' => UploadedFile::fake()->createWithContent('furips2.txt', $furips2Content),
            'excel' => UploadedFile::fake()->createWithContent('glosas.xlsx', $excelContent),
        ]);

        $jobId = (string) $uploadResponse->json('job_id');

        $this->postJson('/api/reacondicionar/' . $jobId, [
            'modo_target' => 'glosado',
            'facturas_objetivo' => ['FECR277821'],
        ])->assertOk();

        $processResponse = $this->postJson('/api/process/' . $jobId);
        $processResponse->assertOk()
            ->assertJsonPath('ok', true)
            ->assertJsonPath('result.resumen.glosas_exitosas', 2);

        $resultados = $processResponse->json('result.resultados_glosas', []);
        $this->assertCount(2, array_values(array_filter($resultados, fn (array $item): bool => ($item['factura'] ?? '') === 'FECR277821' && ($item['codigo_glosa'] ?? '') === '2108')));

        $furips2Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS2_corregido_' . $jobId . '.txt');
        $rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips2Output) ?: [])));
        $this->assertCount(10, $rows);

        $columns0 = str_getcsv($rows[0]);
        $columns1 = str_getcsv($rows[1]);
        $columns2 = str_getcsv($rows[2]);
        $columns3 = str_getcsv($rows[3]);
        $columns4 = str_getcsv($rows[4]);
        $columns5 = str_getcsv($rows[5]);
        $columns6 = str_getcsv($rows[6]);
        $columns7 = str_getcsv($rows[7]);
        $columns8 = str_getcsv($rows[8]);
        $columns9 = str_getcsv($rows[9]);

        $this->assertSame('13472', $columns0[3] ?? null);
        $this->assertSame('0', $columns0[5] ?? null);
        $this->assertSame('39004', $columns1[3] ?? null);
        $this->assertStringContainsString('13472 HONORARIOS CIRUJANO GRUPO 06', $columns1[4] ?? '');
        $this->assertSame('39104', $columns2[3] ?? null);
        $this->assertSame('94100', $columns2[8] ?? null);
        $this->assertStringContainsString('13472 HONORARIOS ANESTESIA GRUPO 06', $columns2[4] ?? '');
        $this->assertSame('39117', $columns3[3] ?? null);
        $this->assertSame('41400', $columns3[8] ?? null);
        $this->assertStringContainsString('13472 HONORARIOS AYUDANTIA GRUPO 06', $columns3[4] ?? '');
        $this->assertSame('13471', $columns4[3] ?? null);
        $this->assertSame('0', $columns4[5] ?? null);
        $this->assertSame('39011', $columns5[3] ?? null);
        $this->assertStringContainsString('13471 HONORARIOS CIRUJANO GRUPO 13', $columns5[4] ?? '');
        $this->assertSame('39111', $columns6[3] ?? null);
        $this->assertSame('525250', $columns6[8] ?? null);
        $this->assertSame('39124', $columns7[3] ?? null);
        $this->assertSame('254630', $columns7[8] ?? null);
        $this->assertSame('39215', $columns8[3] ?? null);
        $this->assertSame('1368660', $columns8[8] ?? null);
        $this->assertSame('39304', $columns9[3] ?? null);
        $this->assertSame('649030', $columns9[8] ?? null);

        $furips1Output = Storage::disk('local')->get('jobs/' . $jobId . '/processed/FURIPS1_corregido_' . $jobId . '.txt');
        $furips1Rows = array_values(array_filter(array_map('trim', preg_split('/\r\n|\n|\r/', $furips1Output) ?: [])));
        $this->assertCount(1, $furips1Rows);
        $furips1Columns = str_getcsv($furips1Rows[0]);
        $this->assertSame('3978370', $furips1Columns[96] ?? null);
        $this->assertSame('3978370', $furips1Columns[97] ?? null);
    }
}