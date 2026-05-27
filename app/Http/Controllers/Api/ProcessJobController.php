<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Audit\UseCases\RunAudit;
use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Enums\JobStatus;
use App\Http\Controllers\Controller;
use App\Jobs\RunAuditJob;
use Illuminate\Http\JsonResponse;
use RuntimeException;

final class ProcessJobController extends Controller
{
    public function __invoke(string $jobId, RunAudit $useCase, JobRepository $jobs): JsonResponse
    {
        if (config('queue.default') !== 'sync') {
            $job = $jobs->find($jobId);
            if ($job === null) {
                return response()->json([
                    'ok' => false,
                    'error' => 'Job no encontrado',
                ], 404);
            }

            if ($job->status === JobStatus::Running) {
                return response()->json([
                    'ok' => false,
                    'error' => 'Ya está en ejecución',
                ], 409);
            }

            if ($job->status !== JobStatus::Reconditioned) {
                return response()->json([
                    'ok' => false,
                    'error' => 'Primero debes ejecutar el reacondicionamiento',
                ], 409);
            }

            RunAuditJob::dispatch($jobId);

            return response()->json([
                'ok' => true,
                'job_id' => $jobId,
                'status' => 'queued',
                'mensaje' => 'Auditoria encolada',
            ], 202);
        }

        try {
            $result = $useCase->handle($jobId);
        } catch (RuntimeException $exception) {
            $message = $exception->getMessage();
            $status = match ($message) {
                'Job no encontrado' => 404,
                'Ya está en ejecución', 'Primero debes ejecutar el reacondicionamiento' => 409,
                default => 422,
            };

            return response()->json([
                'ok' => false,
                'error' => $message,
            ], $status);
        }

        return response()->json($result);
    }
}