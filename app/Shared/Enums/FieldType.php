<?php

declare(strict_types=1);

namespace App\Shared\Enums;

enum FieldType: string
{
    case Alphanumeric = 'alfanumerico';
    case Numeric = 'numerico';
    case Date = 'fecha';
    case Time = 'hora';
    case NumericWithoutDecimals = 'numerico_sin_decimales';
    case NumericGreaterThanOrEqualZero = 'numerico_mayor_o_cero';
}