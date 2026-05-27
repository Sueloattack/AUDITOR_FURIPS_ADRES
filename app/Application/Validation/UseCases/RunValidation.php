<?php

declare(strict_types=1);

namespace App\Application\Validation\UseCases;

use App\Application\Validation\DTO\RunValidationInput;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use App\Domain\Jobs\Enums\JobStatus;
use App\Domain\Validation\Services\FuripsPlanoValidator;
use App\Infrastructure\Jobs\JobArtifactStorage;

final class RunValidation
{
    public function __construct(
        private readonly JobRepository $jobs,
        private readonly JobArtifactStorage $artifacts,
        private readonly FuripsPlanoValidator $validator,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function handle(RunValidationInput $input): array
    {
        $job = $this->createJob($input);

        return $this->execute($job->jobId);
    }

    public function createJob(RunValidationInput $input): AuditJob
    {
        $jobId = bin2hex(random_bytes(4));
        $paths = [
            'furips1' => $this->artifacts->storeRequiredFile($jobId, 'val_furips1', $input->furips1),
            'furips2' => $this->artifacts->storeRequiredFile($jobId, 'val_furips2', $input->furips2),
        ];

        $job = new AuditJob(
            jobId: $jobId,
            status: JobStatus::Validating,
            logs: [],
            result: null,
            error: null,
            createdAt: now()->toIso8601String(),
            paths: $paths,
            invoiceFiles: $this->artifacts->storeInvoiceFiles($jobId, $input->facturasPdf),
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

        $paths = $job->paths;

        $logs = [];
        $log = function (string $message, string $level = 'INFO') use (&$logs): void {
            $logs[] = [
                'ts' => now()->format('H:i:s'),
                'nivel' => $level,
                'mensaje' => $message,
            ];
        };

        try {
            $result = $this->validator->handle(
                jobId: $jobId,
                furips1StoragePath: $paths['furips1'],
                furips2StoragePath: $paths['furips2'],
                invoiceFiles: $job->invoiceFiles,
                logger: $log,
            );

            $this->jobs->save(new AuditJob(
                jobId: $jobId,
                status: JobStatus::Validated,
                logs: $logs,
                result: $result,
                error: null,
                createdAt: $job->createdAt,
                paths: $paths,
                invoiceFiles: $job->invoiceFiles,
            ));

            return [
                'ok' => true,
                'job_id' => $jobId,
                'status' => JobStatus::Validated->value,
                'mensaje' => 'Validacion completada',
                'result' => $result,
            ];
        } catch (\Throwable $exception) {
            $log('[VALIDADOR] ERROR: ' . $exception->getMessage(), 'ERROR');

            $this->jobs->save(new AuditJob(
                jobId: $jobId,
                status: JobStatus::Error,
                logs: $logs,
                result: null,
                error: $exception->getMessage(),
                createdAt: $job->createdAt,
                paths: $paths,
                invoiceFiles: $job->invoiceFiles,
            ));

            throw $exception;
        }
    }
}