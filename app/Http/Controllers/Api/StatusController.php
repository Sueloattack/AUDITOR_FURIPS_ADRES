<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\System\UseCases\GetSystemStatus;
use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;

final class StatusController extends Controller
{
    public function __invoke(GetSystemStatus $useCase): JsonResponse
    {
        return response()->json($useCase->handle());
    }
}