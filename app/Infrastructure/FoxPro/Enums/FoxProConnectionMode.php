<?php

declare(strict_types=1);

namespace App\Infrastructure\FoxPro\Enums;

enum FoxProConnectionMode: string
{
    case PdoOdbc = 'pdo_odbc';
    case Odbc = 'odbc';
    case ComAdodb = 'com_adodb';
}