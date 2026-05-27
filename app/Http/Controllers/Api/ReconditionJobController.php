<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Reconditioning\DTO\ReconditionJobInput;
use App\Application\Reconditioning\UseCases\RunReconditioning;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Enums\JobStatus;
use App\Http\Controllers\Controller;
use App\Jobs\RunReconditioningJob;
use Illuminate\Http\JsonResponse;
use Illuminate\Http\Request;
use RuntimeException;

final class ReconditionJobController extends Controller
{
    public function __invoke(string $jobId, Request $request, RunReconditioning $useCase, JobRepository $jobs): JsonResponse
    {
        $payload = $request->json()->all();
        $facturasObjetivo = $payload['facturas_objetivo'] ?? [];

        if (is_string($facturasObjetivo)) {
            $facturasObjetivo = preg_split('/[\r\n\t,;]+/', $facturasObjetivo) ?: [];
        }

        if (!is_array($facturasObjetivo)) {
            $facturasObjetivo = [];
        }

        $input = new ReconditionJobInput(
            modoTarget: (string) ($payload['modo_target'] ?? $payload['modo'] ?? 'glosado'),
            facturasObjetivo: array_values(array_map(static fn ($value): string => (string) $value, $facturasObjetivo)),
        );

        if (config('queue.default') !== 'sync') {
            $job = $jobs->find($jobId);
            if ($job === null) {
                return response()->json([
                    'ok' => false,
                    'error' => 'Job no encontrado',
                ], 404);
            }

            if (in_array($job->status, [JobStatus::Reconditioning, JobStatus::Running], true)) {
                return response()->json([
                    'ok' => false,
                    'error' => 'El job ya está en ejecución',
                ], 409);
            }

            RunReconditioningJob::dispatch($jobId, $input->modoTarget, $input->facturasObjetivo);

            return response()->json([
                'ok' => true,
                'job_id' => $jobId,
                'status' => 'queued',
                'mensaje' => 'Reacondicionamiento encolado',
            ], 202);
        }

        try {
            $result = $useCase->handle($jobId, $input);
        } catch (RuntimeException $exception) {
            $message = $exception->getMessage();
            $status = $message === 'Job no encontrado'
                ? 404
                : ($message === 'El job ya está en ejecución' ? 409 : 422);

            return response()->json([
                'ok' => false,
                'error' => $message,
            ], $status);
        }

        return response()->json($result);
    }
}