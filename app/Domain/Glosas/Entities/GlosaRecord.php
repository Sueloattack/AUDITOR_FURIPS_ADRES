<?php

declare(strict_types=1);

namespace App\Domain\Glosas\Entities;

final class GlosaRecord
{
    /**
     * @param array<string, mixed> $datosExtra
     */
    public function __construct(
        public string $factura,
        public string $codigoGlosa,
        public string $descripcion,
        public int $filaExcel = 0,
        public array $datosExtra = [],
    ) {
    }

    public function __toString(): string
    {
        return sprintf('Glosa(%s, %s)', $this->factura, $this->codigoGlosa);
    }
}