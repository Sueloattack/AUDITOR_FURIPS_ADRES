<?php

declare(strict_types=1);

namespace App\Infrastructure\Jobs;

use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use Illuminate\Support\Facades\Storage;
use RuntimeException;

final class FileJobRepository implements JobRepository
{
    private const DISK = 'local';

    public function __construct(
        private readonly JobArtifactStorage $artifacts,
    ) {
    }

    public function save(AuditJob $job): void
    {
        $this->artifacts->ensureDirectories();
        $written = Storage::disk(self::DISK)->put(
            $this->artifacts->jobRecordPath($job->jobId),
            json_encode($job->toArray(), JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE | JSON_THROW_ON_ERROR),
        );

        if ($written === false) {
            throw new RuntimeException(sprintf('No se pudo persistir el job %s.', $job->jobId));
        }
    }

    public function find(string $jobId): ?AuditJob
    {
        $path = $this->artifacts->jobRecordPath($jobId);
        if (!Storage::disk(self::DISK)->exists($path)) {
            return null;
        }

        $payload = Storage::disk(self::DISK)->json($path);
        if (!is_array($payload)) {
            throw new RuntimeException(sprintf('El job %s tiene un payload inválido.', $jobId));
        }

        return AuditJob::fromArray($payload);
    }

    /**
     * @return array<int, AuditJob>
     */
    public function all(): array
    {
        $this->artifacts->ensureDirectories();
        $jobs = [];

        foreach (Storage::disk(self::DISK)->files('jobs/records') as $filePath) {
            $payload = Storage::disk(self::DISK)->json($filePath);
            if (!is_array($payload)) {
                continue;
            }

            $jobs[] = AuditJob::fromArray($payload);
        }

        usort(
            $jobs,
            static fn (AuditJob $left, AuditJob $right): int => strcmp($right->createdAt, $left->createdAt),
        );

        return $jobs;
    }
}