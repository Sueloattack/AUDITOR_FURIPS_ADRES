<?php

declare(strict_types=1);

namespace App\Infrastructure\FoxPro\ValueObjects;

use App\Infrastructure\FoxPro\Enums\FoxProConnectionMode;

final class FoxProConnectionConfig
{
    public function __construct(
        public readonly string $sourcePath,
        public readonly FoxProConnectionMode $mode = FoxProConnectionMode::PdoOdbc,
        public readonly string $driver = 'Microsoft Visual FoxPro Driver',
        public readonly bool $exclusive = false,
        public readonly bool $deleted = true,
        public readonly string $collate = 'Machine',
        public readonly string $sourceType = 'DBF',
        public readonly ?string $username = null,
        public readonly ?string $password = null,
    ) {
    }

    public static function fromEnvironment(?FoxProConnectionMode $mode = null): self
    {
        return new self(
            sourcePath: (string) (getenv('FOXPRO_PATH') ?: 'Z:\\'),
            mode: $mode ?? FoxProConnectionMode::PdoOdbc,
            driver: (string) (getenv('FOXPRO_DRIVER') ?: 'Microsoft Visual FoxPro Driver'),
            exclusive: filter_var(getenv('FOXPRO_EXCLUSIVE') ?: '0', FILTER_VALIDATE_BOOL),
            deleted: !filter_var(getenv('FOXPRO_DELETED') ?: '1', FILTER_VALIDATE_BOOL, FILTER_NULL_ON_FAILURE) === false,
            collate: (string) (getenv('FOXPRO_COLLATE') ?: 'Machine'),
            sourceType: (string) (getenv('FOXPRO_SOURCE_TYPE') ?: 'DBF'),
            username: getenv('FOXPRO_USER') !== false ? (string) getenv('FOXPRO_USER') : null,
            password: getenv('FOXPRO_PASSWORD') !== false ? (string) getenv('FOXPRO_PASSWORD') : null,
        );
    }
}