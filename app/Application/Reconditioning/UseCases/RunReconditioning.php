<?php

declare(strict_types=1);

namespace App\Application\Reconditioning\UseCases;

use App\Application\Reconditioning\DTO\ReconditionJobInput;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use App\Domain\Jobs\Enums\JobStatus;
use App\Domain\Jobs\Services\TargetInvoiceParser;
use App\Domain\Reconditioning\Services\FuripsReconditioner;
use RuntimeException;

final class RunReconditioning
{
    public function __construct(
        private readonly JobRepository $jobs,
        private readonly FuripsReconditioner $reconditioner,
        private readonly TargetInvoiceParser $invoiceParser,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function handle(string $jobId, ReconditionJobInput $input): array
    {
        $job = $this->jobs->find($jobId);
        if ($job === null) {
            throw new RuntimeException('Job no encontrado');
        }

        if (in_array($job->status, [JobStatus::Reconditioning, JobStatus::Running], true)) {
            throw new RuntimeException('El job ya está en ejecución');
        }

        $facturasObjetivo = $input->facturasObjetivo !== []
            ? $input->facturasObjetivo
            : $job->facturasObjetivo;

        $job = $this->replaceJob(
            $job,
            status: JobStatus::Reconditioning,
            logs: [],
            error: null,
            facturasObjetivo: $facturasObjetivo,
            preprocessResult: null,
            reconditionedPaths: null,
            filterResult: null,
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
            $result = $this->reconditioner->handle(
                jobId: $job->jobId,
                excelStoragePath: (string) ($job->paths['excel'] ?? ''),
                furips1StoragePath: (string) ($job->paths['furips1'] ?? ''),
                furips2StoragePath: (string) ($job->paths['furips2'] ?? ''),
                modoTarget: $input->modoTarget,
                facturasObjetivo: $facturasObjetivo,
                logger: $log,
            );

            $job = $this->replaceJob(
                $job,
                status: JobStatus::Reconditioned,
                logs: $logs,
                error: null,
                facturasObjetivo: $facturasObjetivo,
                preprocessResult: $result,
                reconditionedPaths: [
                    'furips1' => (string) $result['furips1_reacondicionado'],
                    'furips2' => (string) $result['furips2_reacondicionado'],
                ],
                filterResult: isset($result['filter_result']) && is_array($result['filter_result']) ? $result['filter_result'] : null,
            );
            $this->jobs->save($job);

            return [
                'ok' => true,
                'job_id' => $jobId,
                'status' => $job->status->value,
                'mensaje' => 'Reacondicionamiento completado',
                'result' => $result,
            ];
        } catch (\Throwable $exception) {
            $log('[REACOND] ERROR CRITICO: ' . $exception->getMessage(), 'ERROR');

            $job = $this->replaceJob(
                $job,
                status: JobStatus::Error,
                logs: $logs,
                error: $exception->getMessage(),
                facturasObjetivo: $facturasObjetivo,
            );
            $this->jobs->save($job);

            throw $exception;
        }
    }

    /**
     * @param array<int, array{ts: string, nivel: string, mensaje: string}>|null $logs
     * @param array<int, string>|null $facturasObjetivo
     * @param array<string, string>|null $reconditionedPaths
     * @param array<string, mixed>|null $preprocessResult
     * @param array<string, mixed>|null $filterResult
     */
    private function replaceJob(
        AuditJob $job,
        ?JobStatus $status = null,
        ?array $logs = null,
        ?string $error = null,
        ?array $facturasObjetivo = null,
        ?array $reconditionedPaths = null,
        ?array $preprocessResult = null,
        ?array $filterResult = null,
    ): AuditJob {
        return new AuditJob(
            jobId: $job->jobId,
            status: $status ?? $job->status,
            logs: $logs ?? $job->logs,
            result: $job->result,
            error: $error,
            createdAt: $job->createdAt,
            paths: $job->paths,
            invoiceFiles: $job->invoiceFiles,
            facturasObjetivo: $facturasObjetivo ?? $job->facturasObjetivo,
            reconditionedPaths: $reconditionedPaths,
            preprocessResult: $preprocessResult,
            filterResult: $filterResult,
        );
    }
}