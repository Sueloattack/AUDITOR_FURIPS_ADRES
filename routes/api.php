<?php

declare(strict_types=1);

use App\Http\Controllers\Api\DatabaseController;
use App\Http\Controllers\Api\DownloadJobFileController;
use App\Http\Controllers\Api\JobProgressController;
use App\Http\Controllers\Api\ListJobsController;
use App\Http\Controllers\Api\ProcessJobController;
use App\Http\Controllers\Api\ReconditionJobController;
use App\Http\Controllers\Api\RunFuripsPreviController;
use App\Http\Controllers\Api\ShowJobController;
use App\Http\Controllers\Api\StatusController;
use App\Http\Controllers\Api\UploadJobController;
use App\Http\Controllers\Api\ValidatePlanesController;
use Illuminate\Support\Facades\Route;

Route::get('/status', StatusController::class);
Route::get('/test-db', DatabaseController::class);
Route::post('/upload', UploadJobController::class);
Route::get('/jobs', ListJobsController::class);
Route::get('/jobs/{jobId}', ShowJobController::class);
Route::get('/progress/{jobId}', JobProgressController::class);
Route::get('/download/{jobId}/{fileType}', DownloadJobFileController::class);
Route::post('/process/{jobId}', ProcessJobController::class);
Route::post('/reacondicionar/{jobId}', ReconditionJobController::class);
Route::post('/validar', ValidatePlanesController::class);
Route::post('/previ', RunFuripsPreviController::class);
Route::get('/previ', fn () => redirect('/#previ'));