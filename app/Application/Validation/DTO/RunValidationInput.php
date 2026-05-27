<?php

declare(strict_types=1);

namespace App\Application\Validation\DTO;

use Illuminate\Http\UploadedFile;

final class RunValidationInput
{
    /**
     * @param array<int, UploadedFile> $facturasPdf
     */
    public function __construct(
        public UploadedFile $furips1,
        public UploadedFile $furips2,
        public array $facturasPdf = [],
    ) {
    }

    /**
     * @param array<string, mixed> $payload
     */
    public static function fromRequest(array $payload): self
    {
        return new self(
            furips1: $payload['furips1'],
            furips2: $payload['furips2'],
            facturasPdf: isset($payload['facturas_pdf']) && is_array($payload['facturas_pdf']) ? array_values($payload['facturas_pdf']) : [],
        );
    }
}