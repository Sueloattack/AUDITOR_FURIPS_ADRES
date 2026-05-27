<?php

declare(strict_types=1);

namespace App\Domain\Jobs\Contracts;

use App\Domain\Jobs\Entities\AuditJob;

interface JobRepository
{
    public function save(AuditJob $job): void;

    public function find(string $jobId): ?AuditJob;

    /**
     * @return array<int, AuditJob>
     */
    public function all(): array;
}