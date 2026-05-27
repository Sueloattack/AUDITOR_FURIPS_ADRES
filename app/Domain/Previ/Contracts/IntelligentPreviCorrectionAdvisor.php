<?php

declare(strict_types=1);

namespace App\Domain\Previ\Contracts;

interface IntelligentPreviCorrectionAdvisor
{
    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     * @return array<string, mixed>|null
     */
    public function suggest(
        string $invoice,
        string $detail,
        array $furips1Rows,
        array $furips2Rows,
        ?string $pdfText = null,
    ): ?array;
}