<?php

declare(strict_types=1);

namespace App\Application\Previ\UseCases;

use App\Application\Previ\DTO\RunFuripsPreviInput;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use App\Domain\Jobs\Enums\JobStatus;
use App\Domain\Previ\Services\FuripsPreviCorrector;
use App\Infrastructure\Jobs\JobArtifactStorage;

final class RunFuripsPrevi
{
    public function __construct(
        private readonly JobRepository $jobs,
        private readonly JobArtifactStorage $artifacts,
        private readonly FuripsPreviCorrector $corrector,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function handle(RunFuripsPreviInput $input): array
    {
        $job = $this->createJob($input);

        return $this->execute($job->jobId);
    }

    public function createJob(RunFuripsPreviInput $input): AuditJob
    {
        $jobId = bin2hex(random_bytes(4));
        $paths = [
            'furips_zip' => $this->artifacts->storeUploadedFile($jobId, 'furips_previ', $input->furipsZip),
        ];
        $invoiceFiles = [];

        if ($input->consolidadoCsv !== null) {
            $paths['consolidado_csv'] = $this->artifacts->storeUploadedFile($jobId, 'consolidado', $input->consolidadoCsv);
        }

        if ($input->facturasPdf !== []) {
            $invoiceFiles = $this->artifacts->storeInvoiceFiles($jobId, $input->facturasPdf);
        }

        $job = new AuditJob(
            jobId: $jobId,
            status: JobStatus::Running,
            logs: [],
            result: null,
            error: null,
            createdAt: now()->toIso8601String(),
            paths: $paths,
            invoiceFiles: $invoiceFiles,
        );
        $this->jobs->save($job);

        return $job;
    }

    /**
     * @return array<string, mixed>
     */
    public function execute(string $jobId): array
    {
        $job = $this->jobs->find($jobId);
        if ($job === null) {
            throw new \RuntimeException('Job no encontrado');
        }

        $logs = [];
        $log = function (string $message, string $level = 'INFO') use (&$logs): void {
            $logs[] = [
                'ts' => now()->format('H:i:s'),
                'nivel' => $level,
                'mensaje' => $message,
            ];
        };

        try {
            $log('[PREVI] Iniciando correccion automatica del ZIP FURIPS.');
            $result = $this->corrector->handle(
                jobId: $jobId,
                zipStoragePath: $job->paths['furips_zip'],
                csvStoragePath: $job->paths['consolidado_csv'] ?? null,
                invoiceFiles: $job->invoiceFiles,
                logger: $log,
            );
            $log('[PREVI] Correccion terminada.');

            $this->jobs->save(new AuditJob(
                jobId: $jobId,
                status: JobStatus::Completed,
                logs: $logs,
                result: $result,
                error: null,
                createdAt: $job->createdAt,
                paths: $job->paths,
                invoiceFiles: $job->invoiceFiles,
            ));

            return [
                'ok' => true,
                'job_id' => $jobId,
                'status' => JobStatus::Completed->value,
                'mensaje' => 'Correccion Furips Previ completada',
                'result' => $result,
            ];
        } catch (\Throwable $exception) {
            $log('[PREVI] ERROR: ' . $exception->getMessage(), 'ERROR');

            $this->jobs->save(new AuditJob(
                jobId: $jobId,
                status: JobStatus::Error,
                logs: $logs,
                result: null,
                error: $exception->getMessage(),
                createdAt: $job->createdAt,
                paths: $job->paths,
                invoiceFiles: $job->invoiceFiles,
            ));

            throw $exception;
        }
    }
}