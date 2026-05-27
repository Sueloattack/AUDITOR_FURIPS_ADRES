<?php

declare(strict_types=1);

namespace App\Application\System\UseCases;

use App\Infrastructure\Database\MysqlPdoFactory;
use Throwable;

final class TestMysqlConnection
{
    public function __construct(
        private readonly MysqlPdoFactory $factory = new MysqlPdoFactory(),
    ) {
    }

    /**
     * @return array<string, mixed>
     */
    public function handle(): array
    {
        try {
            $pdo = $this->factory->connect();
            $statement = $pdo->query('SHOW TABLES');
            $tables = $statement !== false ? $statement->fetchAll(\PDO::FETCH_COLUMN) : [];

            return [
                'ok' => true,
                'message' => sprintf('Conexion exitosa. %d tabla(s) encontrada(s).', count($tables)),
                'mensaje' => sprintf('Conexion exitosa. %d tabla(s) encontrada(s).', count($tables)),
                'tables' => $tables,
                'tablas' => $tables,
            ];
        } catch (Throwable $throwable) {
            return [
                'ok' => false,
                'message' => $throwable->getMessage(),
                'mensaje' => $throwable->getMessage(),
                'tables' => [],
                'tablas' => [],
            ];
        }
    }
}