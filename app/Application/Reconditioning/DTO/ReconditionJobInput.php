<?php

declare(strict_types=1);

namespace App\Application\Reconditioning\DTO;

final class ReconditionJobInput
{
    /**
     * @param array<int, string> $facturasObjetivo
     */
    public function __construct(
        public string $modoTarget,
        public array $facturasObjetivo,
    ) {
    }
}