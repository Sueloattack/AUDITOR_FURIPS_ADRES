<?php

declare(strict_types=1);

namespace App\Domain\Furips\Services;

final class FuripsCsvParser
{
    /**
     * @return array<int, array<int, string>>|null
     */
    public function parse(string $filePath, int $columnCount): ?array
    {
        if (!is_file($filePath)) {
            return null;
        }

        $contents = @file_get_contents($filePath);
        if ($contents === false) {
            return null;
        }

        return $this->parseContents($contents, $columnCount);
    }

    /**
     * @return array<int, array<int, string>>|null
     */
    public function parseContents(string $contents, int $columnCount, ?string $delimiter = null): ?array
    {
        $normalizedContents = $this->normalizeEncoding($contents);
        $delimiter = $delimiter ?? $this->detectDelimiter($normalizedContents);

        $handle = fopen('php://temp', 'r+');
        if ($handle === false) {
            return null;
        }

        fwrite($handle, $normalizedContents);
        rewind($handle);

        $rows = [];

        while (($row = fgetcsv($handle, 0, $delimiter, '"')) !== false) {
            if ($row === [null]) {
                continue;
            }

            $row = array_map(static fn ($value): string => (string) ($value ?? ''), $row);
            if ($this->isBlankRow($row)) {
                continue;
            }

            $rows[] = $this->normalizeColumnCount($row, $columnCount);
        }

        fclose($handle);

        return $rows;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    public function save(array $rows, string $filePath, ?string $delimiter = null): void
    {
        $delimiter = $delimiter ?? ',';
        $written = @file_put_contents($filePath, $this->render($rows, $delimiter));
        if ($written === false) {
            throw new \RuntimeException(sprintf('No se pudo abrir el archivo para escritura: %s', $filePath));
        }
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    public function render(array $rows, ?string $delimiter = null): string
    {
        $delimiter = $delimiter ?? ',';
        $handle = fopen('php://temp', 'r+');
        if ($handle === false) {
            throw new \RuntimeException('No se pudo abrir el buffer temporal para renderizar el plano.');
        }

        foreach ($rows as $row) {
            fputcsv($handle, $row, $delimiter, '"');
        }

        rewind($handle);
        $contents = stream_get_contents($handle);
        fclose($handle);

        if ($contents === false) {
            throw new \RuntimeException('No se pudo renderizar el contenido del plano.');
        }

        return $contents;
    }

    /**
     * @param array<int, array<int, string>> $rows
     */
    public function renderPreservingOriginal(array $rows, string $originalContents): string
    {
        if ($rows === []) {
            return '';
        }

        $lineEnding = $this->detectLineEnding($originalContents);
        $preserveTrailingLineEnding = $this->hasTrailingLineEnding($originalContents);
        $delimiter = $this->detectDelimiter($originalContents);
        $contents = implode($lineEnding, array_map(fn (array $row): string => $this->renderPlainRow($row, $delimiter), $rows));

        if ($preserveTrailingLineEnding) {
            $contents .= $lineEnding;
        }

        $outputEncoding = $this->detectOutputEncoding($originalContents);
        if ($outputEncoding === 'UTF-8') {
            return $contents;
        }

        $converted = @iconv('UTF-8', $outputEncoding . '//TRANSLIT//IGNORE', $contents);

        return $converted === false ? $contents : $converted;
    }

    /**
     * @param array<int, string> $row
     */
    public function field(array $row, int $index, string $default = ''): string
    {
        return isset($row[$index]) ? trim($row[$index]) : $default;
    }

    private function normalizeEncoding(string $contents): string
    {
        if (preg_match('//u', $contents) === 1) {
            return $contents;
        }

        $converted = @iconv('ISO-8859-1', 'UTF-8//IGNORE', $contents);

        return $converted === false ? $contents : $converted;
    }

    /**
     * @param array<int, string> $row
     */
    private function isBlankRow(array $row): bool
    {
        foreach ($row as $value) {
            if (trim($value) !== '') {
                return false;
            }
        }

        return true;
    }

    /**
     * @param array<int, string> $row
     * @return array<int, string>
     */
    private function normalizeColumnCount(array $row, int $columnCount): array
    {
        $currentCount = count($row);
        if ($currentCount < $columnCount) {
            return array_pad($row, $columnCount, '');
        }

        if ($currentCount > $columnCount) {
            return array_slice($row, 0, $columnCount);
        }

        return $row;
    }

    /**
     * @param array<int, string> $row
     */
    private function renderPlainRow(array $row, string $delimiter): string
    {
        return implode($delimiter, array_map(
            static fn (string $value): string => str_replace(["\r", "\n"], ' ', $value),
            $row,
        ));
    }

    private function detectLineEnding(string $contents): string
    {
        if (str_contains($contents, "\r\n")) {
            return "\r\n";
        }

        if (str_contains($contents, "\n")) {
            return "\n";
        }

        if (str_contains($contents, "\r")) {
            return "\r";
        }

        return PHP_EOL;
    }

    private function hasTrailingLineEnding(string $contents): bool
    {
        return str_ends_with($contents, "\r\n")
            || str_ends_with($contents, "\n")
            || str_ends_with($contents, "\r");
    }

    private function detectOutputEncoding(string $contents): string
    {
        return preg_match('//u', $contents) === 1 ? 'UTF-8' : 'Windows-1252';
    }

    public function detectDelimiter(string $contents): string
    {
        $firstLine = strtok($contents, "\r\n");
        if ($firstLine === false) {
            return ',';
        }

        $numCommas = substr_count($firstLine, ',');
        $numTabs = substr_count($firstLine, "\t");

        return $numTabs > $numCommas ? "\t" : ',';
    }
}