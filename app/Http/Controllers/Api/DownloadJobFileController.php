<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Jobs\UseCases\DownloadJobFile;
use App\Http\Controllers\Controller;
use Symfony\Component\HttpFoundation\BinaryFileResponse;
use Illuminate\Http\JsonResponse;

final class DownloadJobFileController extends Controller
{
    public function __invoke(string $jobId, string $fileType, DownloadJobFile $useCase): BinaryFileResponse|JsonResponse
    {
        $file = $useCase->handle($jobId, $fileType);
        if ($file === null) {
            return response()->json([
                'ok' => false,
                'error' => 'Archivo no encontrado en disco o tipo no disponible',
            ], 404);
        }

        return response()->download($file->absolutePath, $file->downloadName);
    }
}