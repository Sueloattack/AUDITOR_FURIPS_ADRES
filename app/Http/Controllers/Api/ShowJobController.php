<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Jobs\UseCases\GetJobDetails;
use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;

final class ShowJobController extends Controller
{
    public function __invoke(string $jobId, GetJobDetails $useCase): JsonResponse
    {
        $job = $useCase->handle($jobId);
        if ($job === null) {
            return response()->json([
                'ok' => false,
                'error' => 'Job no encontrado',
            ], 404);
        }

        return response()->json($job);
    }
}