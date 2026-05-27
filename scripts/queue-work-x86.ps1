Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$php = 'C:\laragon\bin\php\php-8.2.7-Win32-vs16-x86\php.exe'

Push-Location $projectRoot
try {
    & $php '.\artisan' queue:work database --queue=default --tries=1 --sleep=1 --timeout=1200
}
finally {
    Pop-Location
}