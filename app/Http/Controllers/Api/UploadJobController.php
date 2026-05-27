<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Jobs\DTO\CreateUploadJobInput;
use App\Application\Jobs\UseCases\CreateUploadJob;
use App\Http\Controllers\Controller;
use App\Http\Requests\Api\UploadJobRequest;
use Illuminate\Http\JsonResponse;

final class UploadJobController extends Controller
{
    public function __invoke(UploadJobRequest $request, CreateUploadJob $useCase): JsonResponse
    {
        $job = $useCase->handle(CreateUploadJobInput::fromRequest($request->allFiles() + $request->validated()));

        return response()->json([
            'ok' => true,
            'job_id' => $job->jobId,
            'rutas' => $job->toDetailArray()['rutas'],
            'facturas_objetivo_count' => count($job->facturasObjetivo),
            'facturas_objetivo' => $job->facturasObjetivo,
        ]);
    }
}