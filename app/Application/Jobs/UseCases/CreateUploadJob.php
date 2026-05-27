<?php

declare(strict_types=1);

namespace App\Application\Jobs\UseCases;

use App\Application\Jobs\DTO\CreateUploadJobInput;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Entities\AuditJob;
use App\Domain\Jobs\Enums\JobStatus;
use App\Domain\Jobs\Services\TargetInvoiceParser;
use App\Infrastructure\Jobs\JobArtifactStorage;

final class CreateUploadJob
{
    public function __construct(
        private readonly JobRepository $jobs,
        private readonly JobArtifactStorage $artifacts,
        private readonly TargetInvoiceParser $invoiceParser,
    ) {
    }

    public function handle(CreateUploadJobInput $input): AuditJob
    {
        $jobId = bin2hex(random_bytes(4));

        $paths = [
            'furips1' => $this->artifacts->storeRequiredFile($jobId, 'furips1', $input->furips1),
            'furips2' => $this->artifacts->storeRequiredFile($jobId, 'furips2', $input->furips2),
            'excel' => $this->artifacts->storeRequiredFile($jobId, 'excel', $input->excel),
        ];

        $job = new AuditJob(
            jobId: $jobId,
            status: JobStatus::Uploaded,
            logs: [],
            result: null,
            error: null,
            createdAt: now()->toIso8601String(),
            paths: $paths,
            invoiceFiles: $this->artifacts->storeInvoiceFiles($jobId, $input->facturasPdf),
            facturasObjetivo: $this->invoiceParser->parse($input->facturasObjetivo),
        );

        $this->jobs->save($job);

        return $job;
    }
}