<?php

declare(strict_types=1);

namespace App\Domain\Previ\Contracts;

interface MedicalProfessionalLookup
{
    /**
     * @return array{pedido: string, numd_mprof: string, numr_mprof: string}|null
     */
    public function findByInvoice(string $invoice, ?string $pedido = null): ?array;
}
