<?php

declare(strict_types=1);

namespace App\Domain\Audit\Services;

use App\Domain\Furips\Furips1\Furips1Schema;
use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Glosas\Entities\GlosaRecord;

final class Glosa2103DatesProcessor
{
    private const FIELD_TO_INDEX = [
        'fecha_ingreso' => 79,
        'fecha_egreso' => Furips1Schema::INDEX_FECHA_EGRESO,
    ];

    private const MONTHS = [
        'ENERO' => 1,
        'FEBRERO' => 2,
        'MARZO' => 3,
        'ABRIL' => 4,
        'MAYO' => 5,
        'JUNIO' => 6,
        'JULIO' => 7,
        'AGOSTO' => 8,
        'SEPTIEMBRE' => 9,
        'SETIEMBRE' => 9,
        'OCTUBRE' => 10,
        'NOVIEMBRE' => 11,
        'DICIEMBRE' => 12,
    ];

    private const SUPPORT_KEYWORDS = [
        'SOPORTES?',
        'FISIC[OA]',
        'FOLIO',
        '\\bHC\\b',
        'HISTORIA CLINICA',
        'SE EVIDENCIA',
        'EL INGRESO FUE EL DIA',
    ];

    private const MAGNETIC_KEYWORDS = ['MAGNETIC[OA]', 'FURIPS', 'FORMULARIO'];

    private const OUT_OF_SCOPE_PATTERNS = [
        'FECHA DE EVENTO',
        'EVENTO CATASTROFICO',
        'ACCIDENTE',
        'POLIZA',
        'TIPO DE EVENTO',
        'CONDICION DEL ACCIDENTADO',
        'DOCUMENTO FISICO',
    ];

    public function __construct(
        private readonly FuripsCsvParser $parser,
    ) {
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     * @return array{rows: array<int, array<int, string>>, estado: string, campo_objetivo: string|null, fecha_actual_detectada: string|null, fecha_nueva: string|null, motivo: string, confianza: string, fecha_anterior_furips1: string|null, fecha_nueva_furips1: string|null}
     */
    public function process(GlosaRecord $glosa, array $furips1Rows): array
    {
        $rowsOut = array_map(static fn (array $row): array => array_values($row), $furips1Rows);
        $rowIndex = $this->findFurips1RowIndex($rowsOut, $glosa->factura);
        $desc = mb_strtoupper($glosa->descripcion);

        // Soporte para inconsistencias generales de la glosa 2103
        if ($rowIndex !== null) {
            // Placa de vehículo (ej: FECR360105 DOK65K vs DOK65G)
            if (str_contains($desc, 'PLACA') && preg_match('/(?:FISIC[OA]S?\s+PLACA\s+|PLACA\s+FISIC[OA]\s*:?\s*)([A-Z0-9]{5,7})/i', $desc, $m)) {
                $placaAnt = $rowsOut[$rowIndex][29] ?? '';
                $placaNueva = mb_strtoupper(trim($m[1]));
                $rowsOut[$rowIndex][29] = $placaNueva;

                return [
                    'rows' => $rowsOut,
                    'estado' => 'SUBSANADO_FIRME',
                    'campo_objetivo' => 'placa_vehiculo',
                    'fecha_actual_detectada' => $placaAnt,
                    'fecha_nueva' => $placaNueva,
                    'motivo' => sprintf('Placa corregida a %s según soporte físico', $placaNueva),
                    'confianza' => 'alta',
                    'fecha_anterior_furips1' => $placaAnt,
                    'fecha_nueva_furips1' => $placaNueva,
                ];
            }

            // Condición de víctima (ej: FECR360168 PEATON vs CICLISTA)
            if (str_contains($desc, 'CONDICION') && str_contains($desc, 'PEATON')) {
                $condAnt = $rowsOut[$rowIndex][18] ?? '';
                $rowsOut[$rowIndex][18] = '1'; // 1 = Peatón

                return [
                    'rows' => $rowsOut,
                    'estado' => 'SUBSANADO_FIRME',
                    'campo_objetivo' => 'condicion_victima',
                    'fecha_actual_detectada' => $condAnt,
                    'fecha_nueva' => '1',
                    'motivo' => 'Condición de víctima corregida a Peatón (1) según soporte',
                    'confianza' => 'alta',
                    'fecha_anterior_furips1' => $condAnt,
                    'fecha_nueva_furips1' => '1',
                ];
            }

            // Póliza (ej: FERR2374 13063262006400)
            if (str_contains($desc, 'POLIZA') && preg_match('/(?:FISIC[OA]\s*:?\s*)([0-9]{10,20})/i', $desc, $m)) {
                $polAnt = $rowsOut[$rowIndex][32] ?? '';
                $polNueva = trim($m[1]);
                $rowsOut[$rowIndex][32] = $polNueva;

                return [
                    'rows' => $rowsOut,
                    'estado' => 'SUBSANADO_FIRME',
                    'campo_objetivo' => 'numero_poliza_soat',
                    'fecha_actual_detectada' => $polAnt,
                    'fecha_nueva' => $polNueva,
                    'motivo' => sprintf('Póliza corregida a %s según soporte físico', $polNueva),
                    'confianza' => 'alta',
                    'fecha_anterior_furips1' => $polAnt,
                    'fecha_nueva_furips1' => $polNueva,
                ];
            }

            // Fecha de evento (ej: FECR357900 14/01/2026)
            if ((str_contains($desc, 'FECHA DEL EVENTO') || str_contains($desc, 'EVENTO CATASTROFICO')) && preg_match('/(?:REFIERE\s+FECHA\s+DEL\s+EVENTO\s+|FISIC[OA]\s*:?\s*)([0-9]{2}[\/\-][0-9]{2}[\/\-][0-9]{4})/i', $desc, $m)) {
                $fecAnt = $rowsOut[$rowIndex][22] ?? '';
                $fecNueva = str_replace('-', '/', trim($m[1]));
                $rowsOut[$rowIndex][22] = $fecNueva;

                return [
                    'rows' => $rowsOut,
                    'estado' => 'SUBSANADO_FIRME',
                    'campo_objetivo' => 'fecha_ocurrencia_evento',
                    'fecha_actual_detectada' => $fecAnt,
                    'fecha_nueva' => $fecNueva,
                    'motivo' => sprintf('Fecha de evento corregida a %s según soporte físico', $fecNueva),
                    'confianza' => 'alta',
                    'fecha_anterior_furips1' => $fecAnt,
                    'fecha_nueva_furips1' => $fecNueva,
                ];
            }
        }

        $parsed = $this->parseAnnotation($glosa->descripcion);

        if ($parsed === null) {
            return [
                'rows' => $rowsOut,
                'estado' => 'IGNORAR_FUERA_DE_ALCANCE',
                'campo_objetivo' => null,
                'fecha_actual_detectada' => null,
                'fecha_nueva' => null,
                'motivo' => 'La glosa 2103 no corresponde a campos subsanables automáticos de FURIPS1.',
                'confianza' => 'alta',
                'fecha_anterior_furips1' => null,
                'fecha_nueva_furips1' => null,
            ];
        }

        $campoObjetivo = $parsed['campo_objetivo'];
        $fechaNuevaIso = $parsed['fecha_nueva'];
        $fechaAnterior = null;
        $fechaNuevaFurips1 = null;

        if ($parsed['estado'] === 'SUBSANADO_FIRME' && is_string($campoObjetivo) && isset(self::FIELD_TO_INDEX[$campoObjetivo]) && is_string($fechaNuevaIso) && $fechaNuevaIso !== '') {
            if ($rowIndex !== null) {
                $fieldIndex = self::FIELD_TO_INDEX[$campoObjetivo];
                $fechaAnterior = $this->parser->field($rowsOut[$rowIndex], $fieldIndex);
                $fechaNuevaFurips1 = $this->isoToFurips1Date($fechaNuevaIso);
                $rowsOut[$rowIndex][$fieldIndex] = $fechaNuevaFurips1;
            } else {
                $parsed['estado'] = 'REQUIERE_REVISION';
                $parsed['motivo'] = 'La factura no existe en FURIPS1 para aplicar la correccion de fecha.';
                $parsed['confianza'] = 'baja';
            }
        }

        return [
            'rows' => $rowsOut,
            'estado' => $parsed['estado'],
            'campo_objetivo' => $campoObjetivo,
            'fecha_actual_detectada' => $parsed['fecha_actual_detectada'],
            'fecha_nueva' => $fechaNuevaIso,
            'motivo' => $parsed['motivo'],
            'confianza' => $parsed['confianza'],
            'fecha_anterior_furips1' => $fechaAnterior,
            'fecha_nueva_furips1' => $fechaNuevaFurips1,
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips1Rows
     */
    private function findFurips1RowIndex(array $furips1Rows, string $factura): ?int
    {
        $facturaNormalizada = trim($factura);
        foreach ($furips1Rows as $index => $row) {
            if ($this->parser->field($row, Furips1Schema::INDEX_FACTURA) === $facturaNormalizada) {
                return $index;
            }
        }

        return null;
    }

    /**
     * @return array{estado: string, campo_objetivo: string|null, fecha_actual_detectada: string|null, fecha_nueva: string|null, motivo: string, confianza: string}|null
     */
    private function parseAnnotation(string $annotation): ?array
    {
        $text = $this->normalizeText($annotation);
        if ($text === '') {
            return null;
        }

        foreach (self::OUT_OF_SCOPE_PATTERNS as $pattern) {
            if (preg_match('/' . $pattern . '/i', $text) === 1 && preg_match('/INGRESO|EGRESO|EGREO|FECHAS DE ATENCION/i', $text) !== 1) {
                return null;
            }
        }

        $hasIngreso = str_contains($text, 'INGRESO');
        $hasEgreso = str_contains($text, 'EGRESO') || str_contains($text, 'EGREO');
        if (!$hasIngreso && !$hasEgreso) {
            return null;
        }

        if ($hasIngreso && $hasEgreso) {
            return [
                'estado' => 'NO_SUBSANABLE_AUTOMATICO',
                'campo_objetivo' => 'ambos',
                'fecha_actual_detectada' => null,
                'fecha_nueva' => null,
                'motivo' => 'La glosa menciona ingreso y egreso a la vez; con solo la anotacion no es suficientemente seguro corregir automaticamente ambos campos.',
                'confianza' => 'baja',
            ];
        }

        $field = $hasIngreso ? 'fecha_ingreso' : 'fecha_egreso';
        $explicitSupport = $this->nearestDateAfter($text, [
            'SE EVIDENCIA(?: EN)?(?: FOLIO)?(?: \d+)?',
            'SOPORTES?(?: \w+){0,6}',
            'FISIC[OA](?: \w+){0,6}',
            '\\bHC\\b(?: \w+){0,6}',
            'HISTORIA CLINICA(?: \w+){0,6}',
            'EL INGRESO FUE EL DIA',
        ]);
        $explicitMagnetic = $this->nearestDateAfter($text, self::MAGNETIC_KEYWORDS);

        if ($explicitSupport !== null && $explicitMagnetic !== null && $explicitSupport !== $explicitMagnetic) {
            return [
                'estado' => 'SUBSANADO_FIRME',
                'campo_objetivo' => $field,
                'fecha_actual_detectada' => $explicitMagnetic,
                'fecha_nueva' => $explicitSupport,
                'motivo' => 'La anotacion trae fecha soporte/fisica/HC explicita y fecha magnetica explicita.',
                'confianza' => 'alta',
            ];
        }

        if ($explicitSupport !== null && $explicitMagnetic === null) {
            return [
                'estado' => 'SUBSANADO_FIRME',
                'campo_objetivo' => $field,
                'fecha_actual_detectada' => null,
                'fecha_nueva' => $explicitSupport,
                'motivo' => 'La anotacion trae una fecha soporte/fisica/HC explicita para el campo objetivo.',
                'confianza' => 'media',
            ];
        }

        if (preg_match('/(FECHA(?:S)?(?: DE)? (?:INGRESO|EGRESO|EGREO)).*?(SE EVIDENCIA|FOLIO|SOPORTES?|FISIC[OA]|HC).*?((?:20\d{2}[\/\-\s]\d{1,2}[\/\-\s]\d{1,2})|(?:\d{1,2}[\/\-\s]\d{1,2}[\/\-\s]20\d{2})|(?:\d{1,2}\s+DE\s+[A-Z]+\s+20\d{2}))/i', $text, $matches) === 1) {
            $dates = $this->extractDatesWithPosition($matches[0]);
            if ($dates !== []) {
                return [
                    'estado' => 'SUBSANADO_FIRME',
                    'campo_objetivo' => $field,
                    'fecha_actual_detectada' => $explicitMagnetic,
                    'fecha_nueva' => $dates[array_key_last($dates)]['date'],
                    'motivo' => 'La anotacion trae una fecha soporte explicita asociada al campo objetivo.',
                    'confianza' => 'media',
                ];
            }
        }

        foreach (self::SUPPORT_KEYWORDS as $pattern) {
            if (preg_match('/' . $pattern . '/i', $text) === 1) {
                return [
                    'estado' => 'NO_SUBSANABLE_AUTOMATICO',
                    'campo_objetivo' => $field,
                    'fecha_actual_detectada' => $explicitMagnetic,
                    'fecha_nueva' => null,
                    'motivo' => 'La glosa remite a soporte o folio, pero no transcribe una fecha explicita suficientemente clara para corregir automaticamente.',
                    'confianza' => 'media',
                ];
            }
        }

        return [
            'estado' => 'REQUIERE_REVISION',
            'campo_objetivo' => $field,
            'fecha_actual_detectada' => $explicitMagnetic,
            'fecha_nueva' => null,
            'motivo' => 'La glosa es de ingreso/egreso, pero no trae una fecha soporte explicita suficientemente clara para corregir automaticamente.',
            'confianza' => 'baja',
        ];
    }

    /**
     * @return array<int, array{start: int, end: int, date: string, raw: string}>
     */
    private function extractDatesWithPosition(string $text): array
    {
        $normalized = $this->normalizeText($text);
        $dates = [];

        if (preg_match_all('/(?<!\d)(20\d{2})[\/\-\s](\d{1,2})[\/\-\s](\d{1,2})(?!\d)/', $normalized, $matches, PREG_OFFSET_CAPTURE) === false) {
            $matches = [];
        }
        if ($matches !== []) {
            foreach ($matches[0] as $index => [$raw, $offset]) {
                $year = (int) $matches[1][$index][0];
                $month = (int) $matches[2][$index][0];
                $day = (int) $matches[3][$index][0];
                if ($month >= 1 && $month <= 12 && $day >= 1 && $day <= 31) {
                    $dates[] = [
                        'start' => $offset,
                        'end' => $offset + strlen($raw),
                        'date' => sprintf('%04d-%02d-%02d', $year, $month, $day),
                        'raw' => $raw,
                    ];
                }
            }
        }

        if (preg_match_all('/(?<!\d)(\d{1,2})[\/\-\s](\d{1,2})[\/\-\s](20\d{2})(?!\d)/', $normalized, $matches, PREG_OFFSET_CAPTURE) !== false) {
            foreach ($matches[0] as $index => [$raw, $offset]) {
                $day = (int) $matches[1][$index][0];
                $month = (int) $matches[2][$index][0];
                $year = (int) $matches[3][$index][0];
                if ($month >= 1 && $month <= 12 && $day >= 1 && $day <= 31) {
                    $dates[] = [
                        'start' => $offset,
                        'end' => $offset + strlen($raw),
                        'date' => sprintf('%04d-%02d-%02d', $year, $month, $day),
                        'raw' => $raw,
                    ];
                }
            }
        }

        if (preg_match_all('/(?<!\d)(\d{1,2})\s+DE\s+([A-Z]+)\s+(20\d{2})(?!\d)/', $normalized, $matches, PREG_OFFSET_CAPTURE) !== false) {
            foreach ($matches[0] as $index => [$raw, $offset]) {
                $day = (int) $matches[1][$index][0];
                $month = self::MONTHS[$matches[2][$index][0]] ?? null;
                $year = (int) $matches[3][$index][0];
                if ($month !== null && $day >= 1 && $day <= 31) {
                    $dates[] = [
                        'start' => $offset,
                        'end' => $offset + strlen($raw),
                        'date' => sprintf('%04d-%02d-%02d', $year, $month, $day),
                        'raw' => $raw,
                    ];
                }
            }
        }

        usort($dates, static fn (array $left, array $right): int => $left['start'] <=> $right['start']);

        return $dates;
    }

    /**
     * @param array<int, string> $keywordPatterns
     */
    private function nearestDateAfter(string $text, array $keywordPatterns): ?string
    {
        $normalized = $this->normalizeText($text);
        $dates = $this->extractDatesWithPosition($normalized);
        $best = null;

        foreach ($keywordPatterns as $pattern) {
            if (preg_match_all('/' . $pattern . '/i', $normalized, $matches, PREG_OFFSET_CAPTURE) === false) {
                continue;
            }

            foreach ($matches[0] as [$raw, $offset]) {
                $position = $offset + strlen($raw);
                foreach ($dates as $date) {
                    if ($date['start'] < $position) {
                        continue;
                    }

                    $candidate = [$date['start'] - $position, $date['start'], $date['date']];
                    if ($best === null || $candidate < $best) {
                        $best = $candidate;
                    }
                    break;
                }
            }
        }

        return $best[2] ?? null;
    }

    private function isoToFurips1Date(string $value): string
    {
        if (preg_match('/^(\d{4})-(\d{2})-(\d{2})$/', trim($value), $matches) !== 1) {
            return trim($value);
        }

        return sprintf('%s/%s/%s', $matches[3], $matches[2], $matches[1]);
    }

    private function normalizeText(?string $value): string
    {
        $text = strtoupper((string) ($value ?? ''));
        $converted = iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $text);
        if ($converted !== false) {
            $text = $converted;
        }

        $text = preg_replace('/\s+/', ' ', $text) ?? $text;

        return trim($text);
    }
}