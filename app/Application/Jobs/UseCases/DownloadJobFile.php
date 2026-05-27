<?php

declare(strict_types=1);

namespace App\Application\Jobs\UseCases;

use App\Application\Jobs\DTO\DownloadedJobFile;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Infrastructure\Jobs\JobArtifactStorage;
use Illuminate\Support\Facades\Storage;

final class DownloadJobFile
{
    public function __construct(
        private readonly JobRepository $jobs,
    ) {
    }

    public function handle(string $jobId, string $fileType): DownloadedJobFile|null
    {
        $job = $this->jobs->find($jobId);
        if ($job === null) {
            return null;
        }

        $storagePath = match ($fileType) {
            'furips1_upload' => $job->paths['furips1'] ?? null,
            'furips2_upload' => $job->paths['furips2'] ?? null,
            'excel_upload' => $job->paths['excel'] ?? null,
            'furips_previ_upload' => $job->paths['furips_zip'] ?? null,
            'validation_report' => is_array($job->result) ? ($job->result['reporte_validacion'] ?? null) : null,
            'furips2' => is_array($job->result) ? ($job->result['furips2_corregido'] ?? null) : null,
            'reporte' => is_array($job->result) ? ($job->result['reporte_excel'] ?? null) : null,
            'furips_previ_zip' => is_array($job->result) ? ($job->result['zip_corregido'] ?? null) : null,
            'previ_report' => is_array($job->result) ? ($job->result['reporte_previ'] ?? null) : null,
            'furips1_reac' => is_array($job->preprocessResult) ? ($job->preprocessResult['furips1_reacondicionado'] ?? null) : null,
            'furips2_reac' => is_array($job->preprocessResult) ? ($job->preprocessResult['furips2_reacondicionado'] ?? null) : null,
            'reporte_reac' => is_array($job->preprocessResult) ? ($job->preprocessResult['reporte_reacondicionamiento'] ?? null) : null,
            default => false,
        };

        if ($storagePath === false) {
            return null;
        }

        if (!is_string($storagePath) || $storagePath === '') {
            return null;
        }

        $absolutePath = $this->absolutePathFor($storagePath);
        if (!is_file($absolutePath)) {
            return null;
        }

        return new DownloadedJobFile(
            absolutePath: $absolutePath,
            downloadName: $this->resolveDownloadName($jobId, $fileType, $absolutePath),
        );
    }

    private function absolutePathFor(string $storagePath): string
    {
        if (str_starts_with($storagePath, DIRECTORY_SEPARATOR) || preg_match('/^[A-Za-z]:\\\\/', $storagePath) === 1) {
            return $storagePath;
        }

        return Storage::disk('local')->path($storagePath);
    }

    private function resolveDownloadName(string $jobId, string $fileType, string $absolutePath): string
    {
        $extension = pathinfo($absolutePath, PATHINFO_EXTENSION);
        $suffix = $extension !== '' ? '.' . $extension : '';

        return match ($fileType) {
            'furips1_upload' => 'FURIPS1_original_' . $jobId . $suffix,
            'furips2_upload' => 'FURIPS2_original_' . $jobId . $suffix,
            'excel_upload' => 'Excel_original_' . $jobId . $suffix,
            'furips_previ_upload' => 'FURIPS_PREVI_original_' . $jobId . $suffix,
            'validation_report' => 'reporte_validacion_' . $jobId . $suffix,
            'furips2' => 'FURIPS2_corregido_final_' . $jobId . $suffix,
            'reporte' => 'reporte_auditoria_final_' . $jobId . $suffix,
            'furips_previ_zip' => 'FURIPS_PREVI_corregido_' . $jobId . $suffix,
            'previ_report' => 'reporte_previ_' . $jobId . $suffix,
            'furips1_reac' => 'FURIPS1_final_' . $jobId . $suffix,
            'furips2_reac' => 'FURIPS2_reacondicionado_' . $jobId . $suffix,
            'reporte_reac' => 'reporte_reacondicionamiento_' . $jobId . $suffix,
            default => pathinfo($absolutePath, PATHINFO_BASENAME),
        };
    }
}