<?php

declare(strict_types=1);

namespace App\Infrastructure\OpenAi;

use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Previ\Contracts\IntelligentPreviCorrectionAdvisor;
use App\Domain\Furips\ValueObjects\FieldDefinition;
use App\Shared\Enums\FieldType;
use Illuminate\Support\Facades\Http;

final class OpenAiPreviCorrectionAdvisor implements IntelligentPreviCorrectionAdvisor
{
    private const API_URL = 'https://api.openai.com/v1/chat/completions';
    private const MAX_F2_ROWS = 25;
    private const MAX_PDF_TEXT_LENGTH = 12000;

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     * @return array<string, mixed>|null
     */
    public function suggest(
        string $invoice,
        string $detail,
        array $furips1Rows,
        array $furips2Rows,
        ?string $pdfText = null,
    ): ?array {
        $apiKey = trim((string) config('services.openai.api_key'));
        $model = trim((string) config('services.openai.model', 'gpt-5.4-mini'));

        if ($apiKey === '' || $model === '') {
            return null;
        }

        if ($furips1Rows === [] && $furips2Rows === []) {
            return null;
        }

        $response = Http::timeout(60)
            ->withToken($apiKey)
            ->acceptJson()
            ->post(self::API_URL, [
                'model' => $model,
                'temperature' => 0.1,
                'response_format' => ['type' => 'json_object'],
                'messages' => [
                    [
                        'role' => 'system',
                        'content' => $this->systemPrompt(),
                    ],
                    [
                        'role' => 'user',
                        'content' => $this->buildUserPrompt($invoice, $detail, $furips1Rows, $furips2Rows, $pdfText),
                    ],
                ],
            ]);

        if (!$response->successful()) {
            return null;
        }

        $content = data_get($response->json(), 'choices.0.message.content');
        if (!is_string($content) || trim($content) === '') {
            return null;
        }

        $decoded = json_decode($content, true);
        if (!is_array($decoded)) {
            return null;
        }

        return $this->sanitizeSuggestion($decoded, $furips2Rows);
    }

    private function systemPrompt(): string
    {
        $circular = @file_get_contents(base_path('circular022.md'));
        $circularExcerpt = is_string($circular) && $circular !== ''
            ? substr(trim(preg_replace('/\s+/u', ' ', $circular) ?? ''), 0, 6000)
            : 'Usa la tabla de la Circular 022 y los esquemas FURIPS para validar catalogos, tipos, longitudes y coherencia entre FURIPS1 y FURIPS2.';

        return implode("\n", [
            'Eres un corrector experto de FURIPS ADRES.',
            'Tu tarea es proponer una correccion automatica segura para un motivo de validacion de Furips Previ.',
            'Responde solo JSON valido.',
            'Si no hay evidencia suficiente, responde {"apply":false,"reason":"..."}.',
            'Nunca inventes datos clinicos. Solo usa el motivo, el contenido actual de FURIPS, la tabla Circular 022 y el texto del PDF si existe.',
            'Para FURIPS2 solo proposes cambios si puedes identificar una fila especifica por consecutivo, codigo o descripcion.',
            'Debes preferir valores permitidos por catalogo y respetar longitudes maximas.',
            'Contexto normativo resumido: ' . $circularExcerpt,
            'JSON esperado: {"apply":bool,"target_plane":"FURIPS1|FURIPS2","field_index":int,"replacement_value":"string","action_message":"string","reason":"string","f2_selector":{"consecutivo":"","codigo_servicio":"","descripcion_contains":""}}',
        ]);
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @param array<int, array<int, string>> $furips2Rows
     */
    private function buildUserPrompt(string $invoice, string $detail, array $furips1Rows, array $furips2Rows, ?string $pdfText): string
    {
        $payload = [
            'invoice' => $invoice,
            'validation_detail' => $detail,
            'furips1_schema' => $this->schemaSummary(Furips1Schema::definitions()),
            'furips2_schema' => $this->schemaSummary(Furips2Schema::definitions()),
            'furips1_rows' => $this->namedRows($furips1Rows, Furips1Schema::definitions()),
            'furips2_rows' => $this->namedRows(array_slice($furips2Rows, 0, self::MAX_F2_ROWS), Furips2Schema::definitions()),
            'pdf_text_excerpt' => $pdfText !== null && trim($pdfText) !== ''
                ? substr(trim($pdfText), 0, self::MAX_PDF_TEXT_LENGTH)
                : null,
            'instructions' => [
                'Corrige solo un campo puntual.',
                'Si el motivo hace referencia a un campo numerado, recuerda que ADRES numera desde 1 y el array usa indice base 0.',
                'Si no puedes justificar la correccion con evidencia directa, devuelve apply=false.',
            ],
        ];

        return json_encode($payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) ?: '{}';
    }

    /**
     * @param array<int, FieldDefinition> $definitions
     * @return array<int, array<string, mixed>>
     */
    private function schemaSummary(array $definitions): array
    {
        $summary = [];

        foreach ($definitions as $index => $definition) {
            $summary[] = [
                'index' => $index,
                'human_position' => $index + 1,
                'name' => $definition->name,
                'max_length' => $definition->maxLength,
                'type' => $definition->type->value,
                'required' => $definition->required,
                'allowed_values' => $definition->allowedValues,
            ];
        }

        return $summary;
    }

    /**
     * @param array<int, array<int, string>> $rows
     * @param array<int, FieldDefinition> $definitions
     * @return array<int, array<string, string>>
     */
    private function namedRows(array $rows, array $definitions): array
    {
        $namedRows = [];

        foreach ($rows as $rowIndex => $row) {
            $mapped = ['_row_index' => (string) $rowIndex];
            foreach ($definitions as $fieldIndex => $definition) {
                $value = trim((string) ($row[$fieldIndex] ?? ''));
                if ($value === '') {
                    continue;
                }

                $mapped[sprintf('%d:%s', $fieldIndex, $definition->name)] = $value;
            }

            $namedRows[] = $mapped;
        }

        return $namedRows;
    }

    /**
     * @param array<string, mixed> $decoded
     * @param array<int, array<int, string>> $furips2Rows
     * @return array<string, mixed>|null
     */
    private function sanitizeSuggestion(array $decoded, array $furips2Rows): ?array
    {
        if (!(bool) ($decoded['apply'] ?? false)) {
            return null;
        }

        $plane = strtoupper(trim((string) ($decoded['target_plane'] ?? '')));
        if (!in_array($plane, ['FURIPS1', 'FURIPS2'], true)) {
            return null;
        }

        $fieldIndex = filter_var($decoded['field_index'] ?? null, FILTER_VALIDATE_INT);
        if (!is_int($fieldIndex) && $fieldIndex !== 0) {
            return null;
        }

        $definitions = $plane === 'FURIPS1' ? Furips1Schema::definitions() : Furips2Schema::definitions();
        if (!isset($definitions[$fieldIndex])) {
            return null;
        }

        $replacementValue = $this->sanitizeReplacementValue((string) ($decoded['replacement_value'] ?? ''));
        $definition = $definitions[$fieldIndex];

        if (mb_strlen($replacementValue) > $definition->maxLength) {
            return null;
        }

        if (!$this->matchesFieldType($replacementValue, $definition)) {
            return null;
        }

        $selector = is_array($decoded['f2_selector'] ?? null) ? $decoded['f2_selector'] : [];
        $sanitized = [
            'target_plane' => $plane,
            'field_index' => $fieldIndex,
            'replacement_value' => $replacementValue,
            'action_message' => trim((string) ($decoded['action_message'] ?? 'Correccion inferida con OpenAI.')),
            'reason' => trim((string) ($decoded['reason'] ?? 'Sin razon detallada.')),
            'f2_consecutivo' => trim((string) ($selector['consecutivo'] ?? '')),
            'f2_codigo_servicio' => trim((string) ($selector['codigo_servicio'] ?? '')),
            'f2_descripcion_contains' => trim((string) ($selector['descripcion_contains'] ?? '')),
        ];

        if ($plane === 'FURIPS2'
            && $sanitized['f2_consecutivo'] === ''
            && $sanitized['f2_codigo_servicio'] === ''
            && $sanitized['f2_descripcion_contains'] === ''
            && count($furips2Rows) !== 1) {
            return null;
        }

        return $sanitized;
    }

    private function sanitizeReplacementValue(string $value): string
    {
        $sanitized = trim(str_replace(["\r", "\n"], ' ', $value));
        $sanitized = preg_replace('/^(?:["\']+)(.*?)(?:["\']+)$/u', '$1', $sanitized) ?? $sanitized;
        $sanitized = preg_replace('/\s+/u', ' ', $sanitized) ?? $sanitized;

        return trim($sanitized);
    }

    private function matchesFieldType(string $value, FieldDefinition $definition): bool
    {
        if ($value === '') {
            return true;
        }

        if (is_array($definition->allowedValues) && $definition->allowedValues !== [] && !in_array($value, $definition->allowedValues, true)) {
            return false;
        }

        return match ($definition->type) {
            FieldType::Numeric,
            FieldType::NumericWithoutDecimals,
            FieldType::NumericGreaterThanOrEqualZero => preg_match('/^\d+$/', $value) === 1,
            FieldType::Date => preg_match('/^(0[1-9]|[12][0-9]|3[01])\/(0[1-9]|1[0-2])\/\d{4}$/', $value) === 1,
            FieldType::Time => preg_match('/^([01][0-9]|2[0-3]):[0-5][0-9]$/', $value) === 1,
            default => true,
        };
    }
}