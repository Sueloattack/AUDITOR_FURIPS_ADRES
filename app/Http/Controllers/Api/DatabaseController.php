<?php

declare(strict_types=1);

namespace App\Http\Controllers\Api;

use App\Application\System\UseCases\TestMysqlConnection;
use App\Http\Controllers\Controller;
use Illuminate\Http\JsonResponse;

final class DatabaseController extends Controller
{
    public function __invoke(TestMysqlConnection $useCase): JsonResponse
    {
        $result = $useCase->handle();
        $statusCode = $result['ok'] ? 200 : 500;

        return response()->json($result, $statusCode);
    }
}