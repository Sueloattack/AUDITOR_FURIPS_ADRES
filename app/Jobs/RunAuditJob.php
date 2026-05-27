<?php

declare(strict_types=1);

namespace App\Jobs;

use App\Application\Audit\UseCases\RunAudit;
use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;

final class RunAuditJob implements ShouldQueue
{
    use Dispatchable;
    use InteractsWithQueue;
    use Queueable;
    use SerializesModels;

    public int $tries = 1;

    public function __construct(
        public readonly string $jobId,
    ) {
    }

    public function handle(RunAudit $useCase): void
    {
        $useCase->handle($this->jobId);
    }
}