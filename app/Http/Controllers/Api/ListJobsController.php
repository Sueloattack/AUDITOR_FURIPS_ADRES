<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\Jobs\UseCases\ListJobs;
use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;

final class ListJobsController extends Controller
{
    public function __invoke(ListJobs $useCase): JsonResponse
    {
        return response()->json($useCase->handle());
    }
}