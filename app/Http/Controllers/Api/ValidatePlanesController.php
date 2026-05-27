<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Validation\DTO\RunValidationInput;
use App\Application\Validation\UseCases\RunValidation;
use App\Http\Controllers\Controller;
use App\Http\Requests\Api\ValidatePlanesRequest;
use App\Jobs\RunValidationJob;
use Illuminate\Http\JsonResponse;

final class ValidatePlanesController extends Controller
{
    public function __invoke(ValidatePlanesRequest $request, RunValidation $useCase): JsonResponse
    {
        $input = RunValidationInput::fromRequest($request->allFiles() + $request->validated());

        if (config('queue.default') === 'sync') {
            $result = $useCase->handle($input);

            return response()->json($result);
        }

        $job = $useCase->createJob($input);
        RunValidationJob::dispatch($job->jobId);

        return response()->json([
            'ok' => true,
            'job_id' => $job->jobId,
            'status' => $job->status->value,
            'mensaje' => 'Validacion encolada',
        ], 202);
    }
}