<?php

declare(strict_types=1);

namespace App\Infrastructure\Database;

use App\Infrastructure\Database\Config\MysqlConfig;
use PDO;
use PDOException;

final class MysqlPdoFactory
{
    public function connect(?MysqlConfig $config = null): PDO
    {
        $config ??= MysqlConfig::fromEnvironment();

        $dsn = sprintf(
            'mysql:host=%s;port=%d;dbname=%s;charset=%s',
            $config->host,
            $config->port,
            $config->database,
            $config->charset,
        );

        try {
            return new PDO(
                $dsn,
                $config->username,
                $config->password,
                [
                    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
                    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
                ],
            );
        } catch (PDOException $exception) {
            throw new PDOException(
                sprintf('No se pudo conectar a MySQL [%s:%d/%s]: %s', $config->host, $config->port, $config->database, $exception->getMessage()),
                (int) $exception->getCode(),
                $exception,
            );
        }
    }
}