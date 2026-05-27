<?php

declare(strict_types=1);

namespace App\Application\Jobs\UseCases;

use App\Domain\Jobs\Contracts\JobRepository;

final class GetJobDetails
{
    public function __construct(
        private readonly JobRepository $jobs,
    ) {
    }

    /**
     * @return array<string, mixed>|null
     */
    public function handle(string $jobId): ?array
    {
        $job = $this->jobs->find($jobId);

        return $job?->toDetailArray();
    }
}