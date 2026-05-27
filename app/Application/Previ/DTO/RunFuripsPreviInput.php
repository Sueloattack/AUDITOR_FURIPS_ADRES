<?php

declare(strict_types=1);

namespace App\Application\Previ\DTO;

use Illuminate\Http\UploadedFile;

final class RunFuripsPreviInput
{
    public function __construct(
        public UploadedFile $furipsZip,
        public ?UploadedFile $consolidadoCsv = null,
    ) {
    }

    /**
     * @param array<string, mixed> $payload
     */
    public static function fromRequest(array $payload): self
    {
        return new self(
            furipsZip: $payload['furips_zip'],
            consolidadoCsv: $payload['consolidado_csv'] ?? null,
        );
    }
}