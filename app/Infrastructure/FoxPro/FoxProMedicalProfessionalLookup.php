<?php

declare(strict_types=1);

namespace App\Infrastructure\FoxPro;

use App\Domain\Previ\Contracts\MedicalProfessionalLookup;
use App\Infrastructure\FoxPro\ValueObjects\FoxProConnectionConfig;
use RuntimeException;

final class FoxProMedicalProfessionalLookup implements MedicalProfessionalLookup
{
    private const DEFAULT_POWERSHELL_X86 = 'C:\\Windows\\SysWOW64\\WindowsPowerShell\\v1.0\\powershell.exe';

    public function __construct(
        private readonly FoxProDsnBuilder $dsnBuilder,
    ) {
    }

    public function findByInvoice(string $invoice, ?string $pedido = null): ?array
    {
        $normalizedPedido = $this->normalizeNumeric($pedido);
        [$serie, $docn] = $this->parseInvoice($invoice);

        if ($normalizedPedido === null && $docn === null) {
            return null;
        }

        $payload = [
            'connection_string' => $this->dsnBuilder->buildOdbcConnectionString(FoxProConnectionConfig::fromEnvironment()),
            'powershell_x86' => (string) (getenv('FOXPRO_POWERSHELL_X86') ?: self::DEFAULT_POWERSHELL_X86),
            'vtfacc_table' => (string) (getenv('FOXPRO_VTFACC_TABLE') ?: sprintf('Z:/GEMA10.D/VENTAS/DATOS/VTFACC%s.dbf', date('y'))),
            'fusoat_table' => (string) (getenv('FOXPRO_FUSOAT_TABLE') ?: 'Z:/GEMA10.D/SALUD/DATOS/FUSOAT02.dbf'),
            'serie' => $serie,
            'docn' => $docn,
            'pedido' => $normalizedPedido,
        ];

        try {
            $json = $this->runPowerShellLookup($payload);
        } catch (\Throwable) {
            return null;
        }

        if ($json === null) {
            return null;
        }

        $decoded = json_decode($json, true);
        if (!is_array($decoded) || !($decoded['found'] ?? false)) {
            return null;
        }

        return [
            'pedido' => trim((string) ($decoded['pedido'] ?? '')),
            'numd_mprof' => trim((string) ($decoded['numd_mprof'] ?? '')),
            'numr_mprof' => trim((string) ($decoded['numr_mprof'] ?? '')),
            'fech_ingre' => trim((string) ($decoded['fech_ingre'] ?? '')),
            'hora_ingre' => trim((string) ($decoded['hora_ingre'] ?? '')),
            'fech_egre' => trim((string) ($decoded['fech_egre'] ?? '')),
            'diag_ingre' => trim((string) ($decoded['diag_ingre'] ?? '')),
            'diag_egre' => trim((string) ($decoded['diag_egre'] ?? '')),
        ];
    }

    /**
     * @param array{connection_string: string, powershell_x86: string, vtfacc_table: string, fusoat_table: string, serie: string, docn: int|null, pedido: string|null} $payload
     */
    private function runPowerShellLookup(array $payload): ?string
    {
        $powershell = $payload['powershell_x86'];
        if (!is_file($powershell)) {
            return null;
        }

        $tempScript = tempnam(sys_get_temp_dir(), 'fox_lookup_');
        if ($tempScript === false) {
            throw new RuntimeException('No se pudo crear el script temporal para consultar FoxPro.');
        }

        $tempScriptPath = $tempScript . '.ps1';
        @rename($tempScript, $tempScriptPath);

        try {
            $written = file_put_contents($tempScriptPath, $this->buildPowerShellScript($payload));
            if ($written === false) {
                throw new RuntimeException('No se pudo escribir el script temporal para consultar FoxPro.');
            }

            $command = sprintf(
                '"%s" -NoProfile -ExecutionPolicy Bypass -File "%s"',
                $powershell,
                $tempScriptPath,
            );

            $descriptors = [
                0 => ['pipe', 'r'],
                1 => ['pipe', 'w'],
                2 => ['pipe', 'w'],
            ];

            $process = proc_open($command, $descriptors, $pipes);
            if (!is_resource($process)) {
                throw new RuntimeException('No se pudo iniciar PowerShell x86 para consultar FoxPro.');
            }

            fclose($pipes[0]);
            $stdout = stream_get_contents($pipes[1]);
            $stderr = stream_get_contents($pipes[2]);
            fclose($pipes[1]);
            fclose($pipes[2]);
            $exitCode = proc_close($process);

            if ($exitCode !== 0 && trim((string) $stdout) === '') {
                $err = trim((string) $stderr);
                $errUtf8 = mb_convert_encoding($err, 'UTF-8', 'auto');
                throw new RuntimeException($errUtf8 !== '' ? $errUtf8 : 'La consulta FoxPro terminó con error.');
            }

            $lines = preg_split('/\r\n|\n|\r/', trim((string) $stdout)) ?: [];
            foreach (array_reverse($lines) as $line) {
                $candidate = trim($line);
                if ($candidate !== '' && str_starts_with($candidate, '{')) {
                    return $candidate;
                }
            }

            return null;
        } finally {
            if (is_file($tempScriptPath)) {
                @unlink($tempScriptPath);
            }
        }
    }

    /**
     * @param array{connection_string: string, vtfacc_table: string, fusoat_table: string, serie: string, docn: int|null, pedido: string|null} $payload
     */
    private function buildPowerShellScript(array $payload): string
    {
        $connectionString = $this->escapePowerShellString($payload['connection_string']);
        $vtfaccTable = $this->escapePowerShellString($payload['vtfacc_table']);
        $fusoatTable = $this->escapePowerShellString($payload['fusoat_table']);
        $serie = $this->escapePowerShellString($payload['serie']);
        $docn = $payload['docn'] !== null ? (string) $payload['docn'] : '';
        $pedido = $payload['pedido'] ?? '';

        return implode(PHP_EOL, [
            "\$connectionString = '{$connectionString}'",
            "\$vtfaccTable = '{$vtfaccTable}'",
            "\$fusoatTable = '{$fusoatTable}'",
            "\$serie = '{$serie}'",
            "\$docn = '{$docn}'",
            "\$pedido = '{$pedido}'",
            '$conn = New-Object System.Data.Odbc.OdbcConnection $connectionString',
            'function Get-FirstValue([System.Data.Odbc.OdbcConnection]$connection, [string]$query, [string]$field) {',
            '    $cmd = $connection.CreateCommand()',
            '    $cmd.CommandText = $query',
            '    $reader = $cmd.ExecuteReader()',
            '    try {',
            '        while ($reader.Read()) {',
            '            return [string]$reader[$field]',
            '        }',
            '    } finally {',
            '        $reader.Close()',
            '    }',
            '    return $null',
            '}',
            'function Format-FoxDate($value) {',
            '    if ($null -eq $value) { return "" }',
            '    $text = [string]$value',
            '    if ([string]::IsNullOrWhiteSpace($text)) { return "" }',
            '    $date = [datetime]::MinValue',
            '    if ([datetime]::TryParse($text, [ref]$date)) {',
            '        return $date.ToString("dd/MM/yyyy")',
            '    }',
            '    return $text.Trim()',
            '}',
            'function Format-FoxTime($value) {',
            '    if ($null -eq $value) { return "" }',
            '    $text = [string]$value',
            '    if ([string]::IsNullOrWhiteSpace($text)) { return "" }',
            '    $date = [datetime]::MinValue',
            '    if ([datetime]::TryParse($text, [ref]$date)) {',
            '        return $date.ToString("HH:mm")',
            '    }',
            '    $time = [timespan]::Zero',
            '    if ([timespan]::TryParse($text, [ref]$time)) {',
            '        return ([datetime]::Today.Add($time)).ToString("HH:mm")',
            '    }',
            '    if ($text -match "^(\\d{4})$") {',
            '        return (([int]$matches[1].Substring(0, 2)).ToString("00") + ":" + $matches[1].Substring(2, 2))',
            '    }',
            '    if ($text -match "^(\\d{1,2}):(\\d{2})") {',
            '        return (([int]$matches[1]).ToString("00") + ":" + $matches[2])',
            '    }',
            '    return $text.Trim()',
            '}',
            'try {',
            '    $conn.Open()',
            '    if ([string]::IsNullOrWhiteSpace($pedido) -and -not [string]::IsNullOrWhiteSpace($docn)) {',
            '        if (-not [string]::IsNullOrWhiteSpace($serie)) {',
            "            \$pedido = Get-FirstValue \$conn \"SELECT pedido FROM '\$vtfaccTable' WHERE serie = '\$serie' AND docn = \$docn ORDER BY docn\" 'pedido'",
            '        }',
            '        if ([string]::IsNullOrWhiteSpace($pedido)) {',
            "            \$pedido = Get-FirstValue \$conn \"SELECT pedido FROM '\$vtfaccTable' WHERE docn = \$docn ORDER BY docn\" 'pedido'",
            '        }',
            '    }',
            '    if ([string]::IsNullOrWhiteSpace($pedido)) {',
            "        Write-Output '{\"found\":false}'",
            '        exit 0',
            '    }',
            '    $cmd2 = $conn.CreateCommand()',
            "    \$cmd2.CommandText = \"SELECT docn, numd_mprof, numr_mprof, fech_ingre, hora_ingre, fech_egre, diag_ingre, diag_salid FROM '\$fusoatTable' WHERE docn = \$pedido ORDER BY docn\"",
            '    $reader2 = $cmd2.ExecuteReader()',
            '    try {',
            '        while ($reader2.Read()) {',
            '            $diagIngre = [string]$reader2["diag_ingre"]',
            '            $diagEgre = [string]$reader2["diag_salid"]',
            '            if ([string]::IsNullOrWhiteSpace($diagIngre)) {',
            "                \$ateTable = 'Z:/GEMA10.D/SALUD/DATOS/ATE_URGEN.dbf'",
            "                \$diagIngre = Get-FirstValue \$conn \"SELECT diag_ingre FROM '\$ateTable' WHERE docn = \$pedido ORDER BY docn\" 'diag_ingre'",
            '            }',
            '            if ([string]::IsNullOrWhiteSpace($diagIngre)) {',
            "                \$epiTable = 'Z:/GEMA10.D/SALUD/DATOS/EPICRISI.dbf'",
            "                \$diagIngre = Get-FirstValue \$conn \"SELECT diag_ingre FROM '\$epiTable' WHERE docn = \$pedido ORDER BY docn\" 'diag_ingre'",
            '            }',
            '            if ([string]::IsNullOrWhiteSpace($diagEgre)) {',
            "                \$epiTable = 'Z:/GEMA10.D/SALUD/DATOS/EPICRISI.dbf'",
            "                \$diagEgre = Get-FirstValue \$conn \"SELECT diag_egre FROM '\$epiTable' WHERE docn = \$pedido ORDER BY docn\" 'diag_egre'",
            '            }',
            '            if ([string]::IsNullOrWhiteSpace($diagEgre) -and -not [string]::IsNullOrWhiteSpace($diagIngre)) {',
            '                $diagEgre = $diagIngre',
            '            }',
            '            [pscustomobject]@{',
            '                found = $true',
            '                pedido = [string]$pedido',
            "                numd_mprof = [string]\$reader2['numd_mprof']",
            "                numr_mprof = [string]\$reader2['numr_mprof']",
            "                fech_ingre = Format-FoxDate \$reader2['fech_ingre']",
            "                hora_ingre = Format-FoxTime \$reader2['hora_ingre']",
            "                fech_egre = Format-FoxDate \$reader2['fech_egre']",
            '                diag_ingre = [string]$diagIngre',
            '                diag_egre = [string]$diagEgre',
            '            } | ConvertTo-Json -Compress',
            '            exit 0',
            '        }',
            '    } finally {',
            '        $reader2.Close()',
            '    }',
            "    Write-Output '{\"found\":false}'",
            '} catch {',
            '    Write-Error $_.Exception.Message',
            '    exit 1',
            '} finally {',
            "    if (\$conn.State -eq 'Open') {",
            '        $conn.Close()',
            '    }',
            '}',
        ]);
    }

    private function escapePowerShellString(string $value): string
    {
        return str_replace("'", "''", $value);
    }

    /**
     * @return array{0: string, 1: int|null}
     */
    private function parseInvoice(string $invoice): array
    {
        $normalized = strtoupper(trim($invoice));
        if (!preg_match('/^(?<serie>[A-Z]+)?(?<docn>\d+)$/', $normalized, $matches)) {
            return ['', null];
        }

        return [
            (string) ($matches['serie'] ?? ''),
            isset($matches['docn']) ? (int) $matches['docn'] : null,
        ];
    }

    private function normalizeNumeric(?string $value): ?string
    {
        $normalized = preg_replace('/\D+/', '', (string) $value);

        return $normalized !== null && $normalized !== '' ? $normalized : null;
    }
}