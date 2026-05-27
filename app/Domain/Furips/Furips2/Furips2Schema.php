<?php

declare(strict_types=1);

namespace App\Domain\Furips\Furips2;

use App\Domain\Furips\ValueObjects\FieldDefinition;
use App\Shared\Enums\FieldType;

final class Furips2Schema
{
    public const COLUMN_COUNT = 9;

    public const INDEX_FACTURA = 0;
    public const INDEX_CONSECUTIVO = 1;
    public const INDEX_TIPO = 2;
    public const INDEX_CODIGO = 3;
    public const INDEX_DESCRIPCION = 4;
    public const INDEX_CANTIDAD = 5;
    public const INDEX_VALOR_UNITARIO = 6;
    public const INDEX_VALOR_TOTAL = 7;
    public const INDEX_VALOR_RECLAMADO = 8;

    public const PARENT_SERVICE_TYPE = '2';
    public const PARENT_QUANTITY = '0';
    public const PARENT_VALUES = '0';

    public const SURGEON_DESCRIPTION_FORMAT = '%s HONORARIOS CIRUJANO GRUPO %02d';
    public const ANESTHESIA_DESCRIPTION_FORMAT = '%s HONORARIOS ANESTESIA GRUPO %02d';
    public const ASSISTANCE_DESCRIPTION_FORMAT = '%s HONORARIOS AYUDANTIA GRUPO %02d';
    public const ROOM_DESCRIPTION_FORMAT = '%s DERECHOS DE SALA GRUPO %02d';
    public const MATERIAL_DESCRIPTION_FORMAT = '%s MATERIALES GRUPO %02d';

    /**
     * @return array<int, FieldDefinition>
     */
    public static function definitions(): array
    {
        static $definitions = null;

        if ($definitions !== null) {
            return $definitions;
        }

        $allowedServiceTypes = ['1', '2', '3', '4', '5', '6', '7', '8'];

        $definitions = [
            0 => new FieldDefinition('numero_factura', 20, FieldType::Alphanumeric, true),
            1 => new FieldDefinition('numero_consecutivo', 20, FieldType::Numeric, true),
            2 => new FieldDefinition('tipo_servicio', 1, FieldType::Numeric, true, $allowedServiceTypes),
            3 => new FieldDefinition('codigo_servicio', 15, FieldType::Alphanumeric, true),
            4 => new FieldDefinition('descripcion_elemento', 100, FieldType::Alphanumeric, true),
            5 => new FieldDefinition('cantidad', 15, FieldType::NumericGreaterThanOrEqualZero, true),
            6 => new FieldDefinition('valor_unitario', 15, FieldType::NumericWithoutDecimals, true),
            7 => new FieldDefinition('valor_total_facturado', 15, FieldType::NumericWithoutDecimals, true),
            8 => new FieldDefinition('valor_total_reclamado', 15, FieldType::NumericWithoutDecimals, true),
        ];

        return $definitions;
    }

    public static function fieldName(int $index): string
    {
        return self::definitions()[$index]?->name ?? sprintf('campo_%d', $index + 1);
    }

    public static function maxLength(int $index): int
    {
        return self::definitions()[$index]?->maxLength ?? 50;
    }

    public static function formatDescription(string $format, string $parentCode, int $group): string
    {
        return substr(sprintf($format, $parentCode, $group), 0, 100);
    }
}