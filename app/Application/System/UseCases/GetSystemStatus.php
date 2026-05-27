<?php

declare(strict_types=1);

namespace App\Application\System\UseCases;

final class GetSystemStatus
{
    /**
     * @return array<string, mixed>
     */
    public function handle(): array
    {
        return [
            'ok' => true,
            'version' => 'php-migration-bootstrap',
            'runtime' => [
                'php_version' => PHP_VERSION,
                'sapi' => PHP_SAPI,
                'os_family' => PHP_OS_FAMILY,
            ],
            'ts' => date(DATE_ATOM),
        ];
    }
}