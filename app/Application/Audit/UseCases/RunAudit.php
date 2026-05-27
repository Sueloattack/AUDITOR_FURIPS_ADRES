<?php

declare(strict_types=1);

namespace App\Application\Audit\UseCases;

use App\Domain\Audit\Services\PartialAuditProcessor;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use App\Domain\Jobs\Enums\JobStatus;
use RuntimeException;

final class RunAudit
{
    public function __construct(
        private readonly JobRepository $jobs,
        private readonly PartialAuditProcessor $processor,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function handle(string $jobId): array
    {
        $job = $this->jobs->find($jobId);
        if ($job === null) {
            throw new RuntimeException('Job no encontrado');
        }

        if ($job->status === JobStatus::Running) {
            throw new RuntimeException('Ya está en ejecución');
        }

        if ($job->status !== JobStatus::Reconditioned) {
            throw new RuntimeException('Primero debes ejecutar el reacondicionamiento');
        }

        $job = new AuditJob(
            jobId: $job->jobId,
            status: JobStatus::Running,
            logs: [],
            result: null,
            error: null,
            createdAt: $job->createdAt,
            paths: $job->paths,
            invoiceFiles: $job->invoiceFiles,
            facturasObjetivo: $job->facturasObjetivo,
            reconditionedPaths: $job->reconditionedPaths,
            preprocessResult: $job->preprocessResult,
            filterResult: $job->filterResult,
        );
        $this->jobs->save($job);

        $logs = [];
        $log = function (string $message, string $level = 'INFO') use (&$logs): void {
            $logs[] = [
                'ts' => now()->format('H:i:s'),
                'nivel' => $level,
                'mensaje' => $message,
            ];
        };

        try {
            $result = $this->processor->handle($job, $log);

            $this->jobs->save(new AuditJob(
                jobId: $job->jobId,
                status: JobStatus::Completed,
                logs: $logs,
                result: $result,
                error: null,
                createdAt: $job->createdAt,
                paths: $job->paths,
                invoiceFiles: $job->invoiceFiles,
                facturasObjetivo: $job->facturasObjetivo,
                reconditionedPaths: $job->reconditionedPaths,
                preprocessResult: $job->preprocessResult,
                filterResult: $job->filterResult,
            ));

            return [
                'ok' => true,
                'job_id' => $jobId,
                'status' => JobStatus::Completed->value,
                'mensaje' => 'Proceso completado',
                'result' => $result,
            ];
        } catch (\Throwable $exception) {
            $log('ERROR CRÍTICO: ' . $exception->getMessage(), 'ERROR');

            $this->jobs->save(new AuditJob(
                jobId: $job->jobId,
                status: JobStatus::Error,
                logs: $logs,
                result: null,
                error: $exception->getMessage(),
                createdAt: $job->createdAt,
                paths: $job->paths,
                invoiceFiles: $job->invoiceFiles,
                facturasObjetivo: $job->facturasObjetivo,
                reconditionedPaths: $job->reconditionedPaths,
                preprocessResult: $job->preprocessResult,
                filterResult: $job->filterResult,
            ));

            throw $exception;
        }
    }
}