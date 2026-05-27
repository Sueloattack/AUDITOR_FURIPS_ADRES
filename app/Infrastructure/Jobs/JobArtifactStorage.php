<?php

declare(strict_types=1);

namespace App\Infrastructure\Jobs;

use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use RuntimeException;

final class JobArtifactStorage
{
    private const DISK = 'local';

    public function storeRequiredFile(string $jobId, string $slot, UploadedFile $file): string
    {
        return $this->storeUploadedFile($jobId, $slot, $file);
    }

    public function storeUploadedFile(string $jobId, string $slot, UploadedFile $file): string
    {
        $extension = mb_strtolower($file->getClientOriginalExtension() !== '' ? $file->getClientOriginalExtension() : $file->extension());
        $path = $file->storeAs(
            sprintf('jobs/%s/uploads', $jobId),
            sprintf('%s_%s.%s', $slot, $jobId, $extension),
            self::DISK,
        );

        if ($path === false) {
            throw new RuntimeException(sprintf('No se pudo guardar el archivo %s para el job %s.', $slot, $jobId));
        }

        return $path;
    }

    /**
     * @param array<int, UploadedFile> $files
     * @return array<int, string>
     */
    public function storeInvoiceFiles(string $jobId, array $files): array
    {
        $storedFiles = [];

        foreach ($files as $index => $file) {
            $extension = mb_strtolower($file->getClientOriginalExtension() !== '' ? $file->getClientOriginalExtension() : $file->extension());
            $baseName = pathinfo($file->getClientOriginalName(), PATHINFO_FILENAME);
            $sanitizedBaseName = Str::slug($baseName, '_');
            if ($sanitizedBaseName === '') {
                $sanitizedBaseName = sprintf('factura_pdf_%d', $index + 1);
            }

            $fileName = sprintf('%02d_%s.%s', $index + 1, $sanitizedBaseName, $extension);
            $path = $file->storeAs(sprintf('jobs/%s/invoices', $jobId), $fileName, self::DISK);

            if ($path === false) {
                throw new RuntimeException(sprintf('No se pudo guardar el PDF %s para el job %s.', $fileName, $jobId));
            }

            $storedFiles[] = $path;
        }

        return $storedFiles;
    }

    public function jobRecordPath(string $jobId): string
    {
        return sprintf('jobs/records/%s.json', $jobId);
    }

    public function ensureDirectories(): void
    {
        Storage::disk(self::DISK)->makeDirectory('jobs/records');
    }
}