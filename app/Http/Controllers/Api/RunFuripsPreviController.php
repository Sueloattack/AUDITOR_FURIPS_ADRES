<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Previ\DTO\RunFuripsPreviInput;
use App\Application\Previ\UseCases\RunFuripsPrevi;
use App\Http\Controllers\Controller;
use App\Http\Requests\Api\RunFuripsPreviRequest;
use App\Jobs\RunFuripsPreviJob;
use Illuminate\Http\JsonResponse;

final class RunFuripsPreviController extends Controller
{
    public function __invoke(RunFuripsPreviRequest $request, RunFuripsPrevi $useCase): JsonResponse
    {
        $input = RunFuripsPreviInput::fromRequest($request->allFiles() + $request->validated());

        if (!$request->boolean('async')) {
            @set_time_limit(0);

            return response()->json($useCase->handle($input));
        }

        $job = $useCase->createJob($input);
        RunFuripsPreviJob::dispatch($job->jobId);

        return response()->json([
            'ok' => true,
            'job_id' => $job->jobId,
            'status' => $job->status->value,
            'mensaje' => 'Correccion Furips Previ encolada',
        ], 202);
    }
}