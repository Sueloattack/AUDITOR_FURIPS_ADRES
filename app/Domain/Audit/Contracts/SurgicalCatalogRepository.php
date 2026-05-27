<?php

declare(strict_types=1);

namespace App\Domain\Audit\Contracts;

interface SurgicalCatalogRepository
{
    /**
     * @return array<string, mixed>|null
     */
    public function findProcedure(string $codigoSoat): ?array;

    /**
     * @return array<string, mixed>|null
     */
    public function findProcedureBySurgeonCode(string $codigoHonorario): ?array;

    /**
     * @return array<string, mixed>|null
     */
    public function findTariff(string $codigoHonorario, ?int $year = null): ?array;

    /**
     * @return array<string, mixed>|null
     */
    public function findRenombre(string $codigoHonorario): ?array;

    /**
     * @return array<int, array<string, mixed>>
     */
    public function findGroupCodes(string $grupoQuirurgico): array;
}