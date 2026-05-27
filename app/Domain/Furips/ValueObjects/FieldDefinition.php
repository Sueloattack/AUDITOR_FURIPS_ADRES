<?php

declare(strict_types=1);

namespace App\Domain\Furips\ValueObjects;

use App\Shared\Enums\FieldType;

final class FieldDefinition
{
    /**
     * @param array<string>|null $allowedValues
     */
    public function __construct(
        public readonly string $name,
        public readonly int $maxLength,
        public readonly FieldType $type,
        public readonly bool $required = false,
        public readonly ?array $allowedValues = null,
    ) {
    }
}