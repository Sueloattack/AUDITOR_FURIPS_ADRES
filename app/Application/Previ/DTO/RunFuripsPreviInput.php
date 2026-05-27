<?php

declare(strict_types=1);

namespace App\Application\Previ\DTO;

use Illuminate\Http\UploadedFile;

final class RunFuripsPreviInput
{
    /**
     * @param array<int, UploadedFile> $facturasPdf
     */
    public function __construct(
        public UploadedFile $furipsZip,
        public ?UploadedFile $consolidadoCsv = null,
        public array $facturasPdf = [],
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
            facturasPdf: isset($payload['facturas_pdf']) && is_array($payload['facturas_pdf']) ? array_values($payload['facturas_pdf']) : [],
        );
    }
}