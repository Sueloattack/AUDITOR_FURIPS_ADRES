<?php

declare(strict_types=1);

namespace App\Infrastructure\Database\Config;

final class MysqlConfig
{
    public function __construct(
        public readonly string $host,
        public readonly int $port,
        public readonly string $database,
        public readonly string $username,
        public readonly string $password,
        public readonly string $charset = 'utf8mb4',
    ) {
    }

    public static function fromEnvironment(): self
    {
        return new self(
            host: (string) (getenv('DB_HOST') ?: 'localhost'),
            port: (int) (getenv('DB_PORT') ?: 3306),
            database: (string) (getenv('DB_NAME') ?: '441'),
            username: (string) (getenv('DB_USER') ?: 'root'),
            password: (string) (getenv('DB_PASSWORD') ?: ''),
        );
    }
}