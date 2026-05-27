<?php

declare(strict_types=1);

namespace App\Domain\Jobs\Enums;

enum JobStatus: string
{
    case Uploaded = 'uploaded';
    case Reconditioning = 'reacondicionando';
    case Reconditioned = 'reacondicionado';
    case Running = 'running';
    case Completed = 'completed';
    case Error = 'error';
    case Validating = 'validating';
    case Validated = 'validated';
}