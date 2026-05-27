<?php

declare(strict_types=1);

namespace App\Application\Jobs\UseCases;

use App\Domain\Jobs\Contracts\JobRepository;

final class ListJobs
{
    public function __construct(
        private readonly JobRepository $jobs,
    ) {
    }

    /**
     * @return array<int, array<string, mixed>>
     */
    public function handle(): array
    {
        return array_map(
            static fn ($job): array => $job->toSummaryArray(),
            $this->jobs->all(),
        );
    }
}