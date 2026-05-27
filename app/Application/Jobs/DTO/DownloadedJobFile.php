<?php

declare(strict_types=1);

namespace App\Application\Jobs\DTO;

final class DownloadedJobFile
{
    public function __construct(
        public string $absolutePath,
        public string $downloadName,
    ) {
    }
}