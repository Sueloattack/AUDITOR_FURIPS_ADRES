Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$php = 'C:\laragon\bin\php\php-8.2.7-Win32-vs16-x86\php.exe'

Push-Location $projectRoot
try {
    & $php '.\artisan' migrate --database=queue_mysql --force
}
finally {
    Pop-Location
}