<?php

declare(strict_types=1);

namespace App\Jobs;

use App\Application\Reconditioning\DTO\ReconditionJobInput;
use App\Application\Reconditioning\UseCases\RunReconditioning;
use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;

final class RunReconditioningJob implements ShouldQueue
{
    use Dispatchable;
    use InteractsWithQueue;
    use Queueable;
    use SerializesModels;

    public int $tries = 1;

    /**
     * @param array<int, string> $facturasObjetivo
     */
    public function __construct(
        public readonly string $jobId,
        public readonly string $modoTarget,
        public readonly array $facturasObjetivo,
    ) {
    }

    public function handle(RunReconditioning $useCase): void
    {
        $useCase->handle(
            $this->jobId,
            new ReconditionJobInput(
                modoTarget: $this->modoTarget,
                facturasObjetivo: $this->facturasObjetivo,
            ),
        );
    }
}