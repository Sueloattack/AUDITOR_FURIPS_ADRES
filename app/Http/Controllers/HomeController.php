<?php

declare(strict_types=1);

namespace App\Http\Controllers;

use App\Application\System\UseCases\GetSystemStatus;
use Illuminate\Contracts\View\View;
use Illuminate\Http\Request;

final class HomeController extends Controller
{
    public function __invoke(Request $request, GetSystemStatus $getSystemStatus): View
    {
        $scheme = $request->getScheme();
        $currentPort = (int) $request->getPort();
        $currentBaseUrl = rtrim(url('/'), '/');
        $basePath = trim((string) parse_url($currentBaseUrl, PHP_URL_PATH), '/');
        $apiBaseUrl = $currentBaseUrl . ($basePath === '' ? '/api' : '/index.php/api');
        $localhostBaseUrl = $scheme . '://localhost' . $this->formatPort($currentPort, $scheme);
        $lanIp = $this->detectLanIp();

        return view('home', [
            'status' => $getSystemStatus->handle(),
            'currentBaseUrl' => $currentBaseUrl,
            'apiBaseUrl' => $apiBaseUrl,
            'localhostBaseUrl' => $localhostBaseUrl,
            'laragonBaseUrl' => $scheme . '://localhost/auditor-furips-adres',
            'laragonLanBaseUrl' => $lanIp !== null ? $scheme . '://' . $lanIp . '/auditor-furips-adres' : null,
            'legacyPublicBaseUrl' => $scheme . '://localhost/PRUEBAS%20FURIPS%202/AUDITOR_FURIPS_ADRES/public',
            'artisanLocalBaseUrl' => $scheme . '://localhost:8000',
            'artisanLanBaseUrl' => $lanIp !== null ? $scheme . '://' . $lanIp . ':8000' : null,
            'lanIp' => $lanIp,
            'apiEndpoints' => [
                ['method' => 'GET', 'path' => '/api/status', 'description' => 'Salud general del motor PHP.'],
                ['method' => 'GET', 'path' => '/api/test-db', 'description' => 'Prueba la conexión MySQL del sistema.'],
                ['method' => 'POST', 'path' => '/api/upload', 'description' => 'Crea un job con FURIPS, Excel y PDFs.'],
                ['method' => 'POST', 'path' => '/api/previ', 'description' => 'Corrige un ZIP de FURIPS con reglas soportadas desde Consolidado.csv.'],
                ['method' => 'POST', 'path' => '/api/reacondicionar/{jobId}', 'description' => 'Genera planos reacondicionados.'],
                ['method' => 'POST', 'path' => '/api/process/{jobId}', 'description' => 'Ejecuta la auditoría final.'],
                ['method' => 'POST', 'path' => '/api/validar', 'description' => 'Valida Circular 022 y coherencia F1/F2.'],
                ['method' => 'GET', 'path' => '/api/jobs', 'description' => 'Lista jobs persistidos.'],
                ['method' => 'GET', 'path' => '/api/jobs/{jobId}', 'description' => 'Consulta un job individual.'],
                ['method' => 'GET', 'path' => '/api/progress/{jobId}', 'description' => 'Consulta progreso y logs del job.'],
                ['method' => 'GET', 'path' => '/api/download/{jobId}/{fileType}', 'description' => 'Descarga artefactos generados.'],
            ],
            'remainingMigrationItems' => [
                'Completar el reacondicionador quirurgico avanzado con clustering economico mas amplio y cierre total de heuristicas legacy.',
                'Cerrar los casos 2108 todavia ambiguos donde la inferencia del bloque requiere mas de un salto de catalogo o evidencia cruzada.',
                'Profundizar /api/validar con OCR de imagen real sobre PDFs escaneados, reglas avanzadas de legacy y reporteria final mas rica que el CSV actual.',
                'Migrar la integracion OpenAI del legacy al flujo Laravel para extraccion y asistencia sobre soportes complejos.',
                'Expandir Furips Previ mas alla del MVP actual: hoy solo corrige motivos soportados por regla fija y omite los que requieren inferencia adicional o datos clinicos faltantes.',
            ],
        ]);
    }

    private function detectLanIp(): ?string
    {
        $hostName = gethostname();
        if ($hostName === false) {
            return null;
        }

        $ips = gethostbynamel($hostName) ?: [];
        foreach ($ips as $ip) {
            if (filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4) === false) {
                continue;
            }

            if (str_starts_with($ip, '127.')) {
                continue;
            }

            return $ip;
        }

        return null;
    }

    private function formatPort(int $port, string $scheme): string
    {
        if (($scheme === 'http' && $port === 80) || ($scheme === 'https' && $port === 443) || $port <= 0) {
            return '';
        }

        return ':' . $port;
    }
}