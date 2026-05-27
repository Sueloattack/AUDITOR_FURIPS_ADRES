<?php

declare(strict_types=1);

namespace App\Domain\Jobs\Services;

final class TargetInvoiceParser
{
    /**
     * @return array<int, string>
     */
    public function parse(?string $rawValue): array
    {
        if ($rawValue === null || trim($rawValue) === '') {
            return [];
        }

        $tokens = preg_split('/[\r\n\t,;]+/', $rawValue) ?: [];
        $facturas = [];
        $seen = [];

        foreach ($tokens as $token) {
            $factura = mb_strtoupper(trim((string) $token));
            if ($factura === '' || isset($seen[$factura])) {
                continue;
            }

            $seen[$factura] = true;
            $facturas[] = $factura;
        }

        return $facturas;
    }
}