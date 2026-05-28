<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Domain\Jobs\Contracts\JobRepository;
use App\Domain\Jobs\Enums\JobStatus;
use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;
use Symfony\Component\HttpFoundation\StreamedResponse;

final class JobProgressController extends Controller
{
    public function __invoke(string $jobId, JobRepository $jobs): StreamedResponse|JsonResponse
    {
        $job = $jobs->find($jobId);
        if ($job === null) {
            return response()->json([
                'ok' => false,
                'error' => 'Job no encontrado',
            ], 404);
        }

        return response()->stream(function () use ($jobId, $jobs): void {
            ignore_user_abort(true);
            @set_time_limit(0);
            $sentLogs = 0;
            $startedAt = microtime(true);

            while (!connection_aborted()) {
                @set_time_limit(30);
                $currentJob = $jobs->find($jobId);
                if ($currentJob === null) {
                    $this->emitPayload([
                        'done' => true,
                        'status' => JobStatus::Error->value,
                        'error' => 'Job no encontrado',
                    ]);
                    return;
                }

                $logs = array_slice($currentJob->logs, $sentLogs);
                foreach ($logs as $log) {
                    $this->emitPayload($log);
                }
                $sentLogs += count($logs);

                if ($this->isTerminalStatus($currentJob->status)) {
                    $this->emitPayload([
                        'done' => true,
                        'status' => $currentJob->status->value,
                        'result' => $this->finalResultFor($currentJob->status, $currentJob->result, $currentJob->preprocessResult),
                        'error' => $currentJob->error,
                    ]);
                    return;
                }

                if ((microtime(true) - $startedAt) >= 120.0) {
                    $this->emitPayload([
                        'done' => false,
                        'status' => $currentJob->status->value,
                        'retry_in_ms' => 2000,
                    ]);
                    return;
                }

                echo ": keep-alive\n\n";
                if (function_exists('ob_flush')) {
                    @ob_flush();
                }
                flush();
                usleep(500000);
            }
        }, 200, [
            'Cache-Control' => 'no-cache',
            'X-Accel-Buffering' => 'no',
            'Connection' => 'keep-alive',
            'Content-Type' => 'text/event-stream',
        ]);
    }

    /**
     * @param array<string, mixed>|null $result
     * @param array<string, mixed>|null $preprocessResult
     * @return array<string, mixed>|null
     */
    private function finalResultFor(JobStatus $status, ?array $result, ?array $preprocessResult): ?array
    {
        if ($status === JobStatus::Reconditioned) {
            return $preprocessResult;
        }

        return $result;
    }

    private function isTerminalStatus(JobStatus $status): bool
    {
        return in_array($status, [JobStatus::Reconditioned, JobStatus::Completed, JobStatus::Validated, JobStatus::Error], true);
    }

    /**
     * @param array<string, mixed> $payload
     */
    private function emitPayload(array $payload): void
    {
        echo 'data: ' . json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR) . "\n\n";
        if (function_exists('ob_flush')) {
            @ob_flush();
        }
        flush();
    }
}