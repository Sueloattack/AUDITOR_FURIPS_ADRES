<?php

declare(strict_types=1);

namespace App\Infrastructure\Audit;

use App\Domain\Audit\Contracts\SurgicalCatalogRepository;
use App\Infrastructure\Database\MysqlPdoFactory;
use PDO;

final class MySqlSurgicalCatalogRepository implements SurgicalCatalogRepository
{
    /**
     * @var array<string, array<string, mixed>|null>
     */
    private array $procedureBySoatCache = [];

    /**
     * @var array<string, array<string, mixed>|null>
     */
    private array $procedureBySurgeonCache = [];

    /**
     * @var array<string, array<string, mixed>|null>
     */
    private array $tariffCache = [];

    /**
     * @var array<string, array<string, mixed>|null>
     */
    private array $renombreCache = [];

    /**
     * @var array<string, array<int, array<string, mixed>>>
     */
    private array $groupCodesCache = [];

    public function __construct(
        private readonly MysqlPdoFactory $factory,
    ) {
    }

    public function findProcedure(string $codigoSoat): ?array
    {
        $codigoSoat = trim($codigoSoat);
        if ($codigoSoat === '') {
            return null;
        }

        if (array_key_exists($codigoSoat, $this->procedureBySoatCache)) {
            return $this->procedureBySoatCache[$codigoSoat];
        }

        $statement = $this->pdo()->prepare('SELECT codigo_soat, nombre_procedimiento, grupo_quirurgico, codigo_honorario FROM honorarios WHERE codigo_soat = ? LIMIT 1');
        $statement->execute([$codigoSoat]);

        return $this->procedureBySoatCache[$codigoSoat] = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
    }

    public function findProcedureBySurgeonCode(string $codigoHonorario): ?array
    {
        $codigoHonorario = trim($codigoHonorario);
        if ($codigoHonorario === '') {
            return null;
        }

        if (array_key_exists($codigoHonorario, $this->procedureBySurgeonCache)) {
            return $this->procedureBySurgeonCache[$codigoHonorario];
        }

        $statement = $this->pdo()->prepare('SELECT codigo_soat, nombre_procedimiento, grupo_quirurgico, codigo_honorario FROM honorarios WHERE codigo_honorario = ? LIMIT 1');
        $statement->execute([$codigoHonorario]);

        return $this->procedureBySurgeonCache[$codigoHonorario] = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
    }

    public function findTariff(string $codigoHonorario, ?int $year = null): ?array
    {
        $codigoHonorario = trim($codigoHonorario);
        if ($codigoHonorario === '') {
            return null;
        }

        $cacheKey = $codigoHonorario . '|' . ($year ?? 'latest');
        if (array_key_exists($cacheKey, $this->tariffCache)) {
            return $this->tariffCache[$cacheKey];
        }

        $pdo = $this->pdo();
        if ($year !== null) {
            $statement = $pdo->prepare('SELECT * FROM tarifas WHERE codigo_honorario = ? AND anio_tarifa = ? LIMIT 1');
            $statement->execute([$codigoHonorario, $year]);
            $row = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
            if ($row !== null) {
                return $this->tariffCache[$cacheKey] = $row;
            }

            $statement = $pdo->prepare('SELECT * FROM tarifas WHERE codigo_honorario = ? ORDER BY ABS(anio_tarifa - ?), anio_tarifa DESC LIMIT 1');
            $statement->execute([$codigoHonorario, $year]);
            return $this->tariffCache[$cacheKey] = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
        }

        $statement = $pdo->prepare('SELECT * FROM tarifas WHERE codigo_honorario = ? ORDER BY anio_tarifa DESC LIMIT 1');
        $statement->execute([$codigoHonorario]);

        return $this->tariffCache[$cacheKey] = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
    }

    public function findRenombre(string $codigoHonorario): ?array
    {
        $codigoHonorario = trim($codigoHonorario);
        if ($codigoHonorario === '') {
            return null;
        }

        if (array_key_exists($codigoHonorario, $this->renombreCache)) {
            return $this->renombreCache[$codigoHonorario];
        }

        $statement = $this->pdo()->prepare('SELECT codigo_honorario, nombre_completo FROM renombres WHERE codigo_honorario = ? LIMIT 1');
        $statement->execute([$codigoHonorario]);
        $row = $statement->fetch(PDO::FETCH_ASSOC) ?: null;
        if ($row === null) {
            return $this->renombreCache[$codigoHonorario] = null;
        }

        $row['tipo'] = $this->inferType((string) ($row['nombre_completo'] ?? ''));

        return $this->renombreCache[$codigoHonorario] = $row;
    }

    public function findGroupCodes(string $grupoQuirurgico): array
    {
        $grupoQuirurgico = str_pad(trim($grupoQuirurgico), 2, '0', STR_PAD_LEFT);
        if ($grupoQuirurgico === '') {
            return [];
        }

        if (array_key_exists($grupoQuirurgico, $this->groupCodesCache)) {
            return $this->groupCodesCache[$grupoQuirurgico];
        }

        $statement = $this->pdo()->prepare('SELECT codigo_honorario, nombre_completo FROM renombres WHERE nombre_completo REGEXP ? ORDER BY codigo_honorario');
        $statement->execute([sprintf(' %s([^0-9]|$)', $grupoQuirurgico)]);
        $rows = $statement->fetchAll(PDO::FETCH_ASSOC) ?: [];

        foreach ($rows as &$row) {
            $row['tipo'] = $this->inferType((string) ($row['nombre_completo'] ?? ''));
        }
        unset($row);

        return $this->groupCodesCache[$grupoQuirurgico] = $rows;
    }

    private function pdo(): PDO
    {
        static $pdo = null;

        if ($pdo instanceof PDO) {
            return $pdo;
        }

        $pdo = $this->factory->connect();

        return $pdo;
    }

    private function inferType(string $name): string
    {
        $normalized = $this->normalizeText($name);

        return match (true) {
            str_contains($normalized, 'CIRUJANO') => 'esp',
            str_contains($normalized, 'ANESTESI') => 'ane',
            str_contains($normalized, 'AYUDANT') => 'ayu',
            str_contains($normalized, 'SALA') => 'sal',
            str_contains($normalized, 'MATERIAL') => 'mat',
            default => 'desconocido',
        };
    }

    private function normalizeText(string $value): string
    {
        $normalized = mb_strtoupper(trim($value));
        $transliterated = iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $normalized);
        if ($transliterated !== false) {
            $normalized = $transliterated;
        }

        $normalized = preg_replace('/[^A-Z0-9 ]+/', ' ', $normalized) ?? $normalized;

        return trim(preg_replace('/\s+/', ' ', $normalized) ?? $normalized);
    }
}