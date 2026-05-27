<?php

declare(strict_types=1);

namespace App\Domain\Jobs\Entities;

use App\Domain\Jobs\Enums\JobStatus;

final class AuditJob
{
    /**
     * @param array<int, array{ts: string, nivel: string, mensaje: string}> $logs
     * @param array<string, mixed>|null $result
     * @param array<string, string> $paths
     * @param array<int, string> $invoiceFiles
     * @param array<int, string> $facturasObjetivo
     * @param array<string, string>|null $reconditionedPaths
     * @param array<string, mixed>|null $preprocessResult
     * @param array<string, mixed>|null $filterResult
     */
    public function __construct(
        public string $jobId,
        public JobStatus $status,
        public array $logs,
        public ?array $result,
        public ?string $error,
        public string $createdAt,
        public array $paths,
        public array $invoiceFiles = [],
        public array $facturasObjetivo = [],
        public ?array $reconditionedPaths = null,
        public ?array $preprocessResult = null,
        public ?array $filterResult = null,
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function toArray(): array
    {
        return [
            'job_id' => $this->jobId,
            'status' => $this->status->value,
            'logs' => $this->logs,
            'result' => $this->result,
            'error' => $this->error,
            'created_at' => $this->createdAt,
            'paths' => $this->paths,
            'invoice_files' => $this->invoiceFiles,
            'facturas_objetivo' => $this->facturasObjetivo,
            'reconditioned_paths' => $this->reconditionedPaths,
            'preprocess_result' => $this->preprocessResult,
            'filter_result' => $this->filterResult,
        ];
    }

    /**
     * @param array<string, mixed> $payload
     */
    public static function fromArray(array $payload): self
    {
        return new self(
            jobId: (string) $payload['job_id'],
            status: JobStatus::from((string) $payload['status']),
            logs: isset($payload['logs']) && is_array($payload['logs']) ? $payload['logs'] : [],
            result: isset($payload['result']) && is_array($payload['result']) ? $payload['result'] : null,
            error: isset($payload['error']) ? (string) $payload['error'] : null,
            createdAt: (string) $payload['created_at'],
            paths: isset($payload['paths']) && is_array($payload['paths']) ? $payload['paths'] : [],
            invoiceFiles: isset($payload['invoice_files']) && is_array($payload['invoice_files']) ? array_values($payload['invoice_files']) : [],
            facturasObjetivo: isset($payload['facturas_objetivo']) && is_array($payload['facturas_objetivo']) ? array_values($payload['facturas_objetivo']) : [],
            reconditionedPaths: isset($payload['reconditioned_paths']) && is_array($payload['reconditioned_paths']) ? $payload['reconditioned_paths'] : null,
            preprocessResult: isset($payload['preprocess_result']) && is_array($payload['preprocess_result']) ? $payload['preprocess_result'] : null,
            filterResult: isset($payload['filter_result']) && is_array($payload['filter_result']) ? $payload['filter_result'] : null,
        );
    }

    /**
     * @return array<string, mixed>
     */
    public function toSummaryArray(): array
    {
        return [
            'job_id' => $this->jobId,
            'status' => $this->status->value,
            'created_at' => $this->createdAt,
            'log_count' => count($this->logs),
        ];
    }

    /**
     * @return array<string, mixed>
     */
    public function toDetailArray(): array
    {
        return [
            'job_id' => $this->jobId,
            'status' => $this->status->value,
            'created_at' => $this->createdAt,
            'logs' => $this->logs,
            'log_count' => count($this->logs),
            'result' => $this->result,
            'error' => $this->error,
            'rutas' => $this->basenameMap($this->paths),
            'invoice_file_count' => count($this->invoiceFiles),
            'facturas_objetivo' => $this->facturasObjetivo,
            'facturas_objetivo_count' => count($this->facturasObjetivo),
            'rutas_reacondicionadas' => $this->reconditionedPaths !== null ? $this->basenameMap($this->reconditionedPaths) : null,
            'preprocess_result' => $this->preprocessResult,
            'filter_result' => $this->filterResult,
        ];
    }

    /**
     * @param array<string, string> $paths
     * @return array<string, string>
     */
    private function basenameMap(array $paths): array
    {
        $result = [];
        foreach ($paths as $key => $path) {
            $result[$key] = pathinfo($path, PATHINFO_BASENAME);
        }

        return $result;
    }
}