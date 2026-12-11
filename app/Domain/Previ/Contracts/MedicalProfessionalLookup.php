<?php

declare(strict_types=1);

namespace App\Domain\Previ\Contracts;

interface MedicalProfessionalLookup
{
    /**
     * @return array{pedido: string, numd_mprof: string, numr_mprof: string, fech_ingre: string, hora_ingre: string, fech_egre: string, diag_ingre?: string, diag_egre?: string}|null
     */
    public function findByInvoice(string $invoice, ?string $pedido = null): ?array;
}
