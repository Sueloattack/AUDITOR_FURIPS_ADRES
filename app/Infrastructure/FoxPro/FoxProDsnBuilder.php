<?php

declare(strict_types=1);

namespace App\Infrastructure\FoxPro;

use App\Infrastructure\FoxPro\ValueObjects\FoxProConnectionConfig;

final class FoxProDsnBuilder
{
    public function buildPdoOdbcDsn(FoxProConnectionConfig $config): string
    {
        return 'odbc:' . $this->buildOdbcConnectionString($config);
    }

    public function buildOdbcConnectionString(FoxProConnectionConfig $config): string
    {
        return sprintf(
            'Driver={%s};SourceType=%s;SourceDB=%s;Exclusive=%s;Collate=%s;NULL=NO;DELETED=%s;BACKGROUNDFETCH=NO;',
            $config->driver,
            $config->sourceType,
            $this->normalizePath($config->sourcePath),
            $config->exclusive ? 'Yes' : 'No',
            $config->collate,
            $config->deleted ? 'YES' : 'NO',
        );
    }

    public function buildAdodbConnectionString(FoxProConnectionConfig $config): string
    {
        return sprintf(
            'Provider=VFPOLEDB;Data Source=%s;Collating Sequence=%s;Deleted=%s',
            $this->normalizePath($config->sourcePath),
            strtoupper($config->collate),
            $config->deleted ? 'true' : 'false',
        );
    }

    private function normalizePath(string $path): string
    {
        $trimmed = trim($path);
        if ($trimmed === '') {
            return 'Z:\\';
        }

        return str_replace('/', '\\', $trimmed);
    }
}