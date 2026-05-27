<?php

declare(strict_types=1);

namespace App\Domain\Audit\Services;

use App\Domain\Furips\Services\FuripsCsvParser;
use App\Domain\Furips\Furips2\Furips2Schema;
use App\Domain\Glosas\Entities\GlosaRecord;

final class GlosaTypeServiceProcessor
{
    private const NON_PROC_2108_ALLOWED = [
        'MEDICAMENTOS',
        'MEDICAMENTO',
        'DISPOSITIVOS MEDICOS',
        'DISPOSITIVO MEDICO',
        'MATERIAL DE OSTEOSINTESIS',
        'OSTEOSINTESIS',
        'INSUMO',
        'INSUMOS',
    ];

    private const EXTERNAL_SUPPORT_PATTERNS = [
        'ORDEN MEDICA',
        'FORMULA MEDICA',
        'EPICRISIS',
        'HISTORIA CLINICA',
        'EVOLUCION',
        'NOTA OPERATORIA',
        'PROTOCOLO OPERATORIO',
        'REPORTE QUIRURGICO',
        'STICKER',
        'SERIAL',
        'LOTE',
        'INVIMA',
        'REGISTRO SANITARIO',
        'SOPORTE DE IMPLANTE',
        'ETIQUETA DEL IMPLANTE',
        'REMISION',
        'RESULTADO DE PATOLOGIA',
        'MEDIDAS EXACTAS',
        'DIFERENTES MEDIDAS',
        'MAS DE 1 PRESENTACION',
    ];

    private const TYPE_SERVICE_PATTERNS = [
        'TIPO DE SERVICIO',
        'RELACIONADO COMO EL TIPO DE SERVICIO',
        'INCONSISTENTE CON .* TIPO DE SERVICIO',
        'REGISTRADO COMO EL TIPO DE SERVICIO',
    ];

    private const TYPE3_PATTERNS = ['TRANSPORTE PRIMARIO', 'AMBULANCIA BASICA', 'TRASLADO PRIMARIO'];
    private const TYPE4_PATTERNS = ['INTERINSTITUCION', 'TRANSPORTE SECUNDARIO', 'TRASLADO DE AMBULANCIA', 'AMBULANCIA MEDICALIZADA'];
    private const TYPE5_PATTERNS = ['NUTRICION ENTERAL', 'NUTRICION PARENTERAL', 'FORMULA MAGISTRAL', 'FORMULA PEDIATRICA', 'BOLSA DE NUTRICION', 'SUPLEMENTO NUTRICIONAL', 'ALIMENTO PARA PROPOSITOS MEDICOS', 'PIVOT', 'NUTRICION'];
    private const TYPE7_PATTERNS = ['OSTEOSINTESIS', 'HTA NANO', 'TORNILLO', 'PLACA', 'CLAVO', 'PIN', 'KIRSCHNER', 'FIBERWIRE', 'ANCLA', 'ARANDELA', 'TUTOR EXTERNO', 'ALAMBRE', 'CERCLAJE', 'FIJADOR', 'CANULAD', 'PROTESIS DE OSTEOSINTESIS', 'BASTONES DE HOFFMAN'];
    private const TYPE6_PATTERNS = ['AQUACEL', 'APOSITO', 'VENDA', 'SONDA', 'CATETER', 'JERINGA', 'BRACE', 'MULETA', 'BASTON', 'CORSET', 'MEDIA HOMBRE', 'MEDIA CALCETIN', 'MUNEQUERA', 'ORTESIS', 'FERULA', 'DRENAJE', 'BOLSA DE COLOSTOMIA', 'STENT', 'FILTRO', 'MALLA', 'GASA', 'COMPRESA', 'ESPUMA', 'HIDROFIBRA', 'YELCO', 'MACROGOTEO', 'LLAVE DE TRES VIAS', 'CONECTOR CLAVE', 'CANULA', 'SONDA NASOGASTRICA', 'CYSTOFLO', 'CUELLO RIGIDO', 'FILADELFIA', '\\bAMBU\\b', 'TUBO ENDOTRAQUEAL', 'SUJETADOR DE TUBO', 'SONDA DE SUCCION', 'PELICULA TRANSPARENTE', 'AGUJA HIPODERMICA', 'AGUJA ESPINAL', 'GUIA DE ENTUBACION', 'ZAPATO PARA YESO', 'PLEUROVAC', 'EQUIPO BOMBA', 'EXTENSION DE ANESTESIA', 'TUBO TRAMPA', 'INCENTIVO RESPIRATORIO', 'MATRIZ OSEA DESMINERALIZADA', 'TROCAR', 'BALON CIFOPLASTIA', 'CEMENTO VERTEBROPLASTIA', 'KIT DE HERRAMIENTAS', 'CABESTRILLO', 'CAMINADOR', 'SILLA DE RUEDAS', 'SISTEMA DE FIJAC', 'MENISCAL', 'SISTEMA DE GESTION DE FLUIDOS', 'SISTEMA DE GASTION DE FLUIDOS', 'SUPER SUTURA'];
    private const TYPE1_PATTERNS = ['AMPOLLA', 'TABLETA', 'CAPSULA', 'JARABE', 'SUSPENSION', 'INYECTABLE', 'VIAL', 'HEPARINA', 'MEROPENEM', 'CEFTRIAXONA', 'DEXAMETASONA', 'CLINDAMICINA', 'VANCOMICINA', 'PARACETAMOL', 'TRAMADOL', 'ALCOHOL', 'ONDANSETRON', 'OMEPRAZOL', 'DIPIRONA', 'CEFAZOLINA', 'NAPROXENO', 'PREGABALINA', 'TAPENTADOL', 'LORAZEPAM', 'QUETIAPINA', 'NOREPINEFRINA', 'VASOPRESINA', 'MIDAZOLAM', 'FENTANYL', 'ACIDO TRANEXAMICO', 'SULBACTAM', 'RINGER', 'CLORURO DE SODIO', 'TOXOIDE TETANICO', 'DEXMEDETOMIDINA', 'POTASIO CLORURO', 'LIDOCAINA', 'RIFAMICINA', 'XENETIX'];
    private const TYPE2_PATTERNS = ['CURACION', 'RADIOGRAFIA', 'TOMOGRAFIA', 'RESONANCIA', 'ECOGRAFIA', 'CONSULTA', 'TERAPIA', 'CIRUGIA', 'GLUCOMETRIA', 'ELECTROCARDIOGRAMA', 'PORTATILES', 'HABITACION', 'SALA ESPECIAL', 'SUERO ORINA Y OTROS', 'CUADRO HEMATICO'];
    private const TYPE8_PATTERNS = ['NO INCLUIDO EN EL MANUAL TARIFARIO', 'NO INCLUIDO EN EL MANUAL', 'NO PBS', 'NO POS'];

    public function __construct(
        private readonly FuripsCsvParser $parser,
    ) {
    }

    public function appliesTo(GlosaRecord $glosa): bool
    {
        $codigo = trim($glosa->codigoGlosa);
        $tipoElemento = $this->normalizeText((string) ($glosa->datosExtra['tipo_elemento'] ?? ''));

        if ($codigo === '2110') {
            return true;
        }

        return $codigo === '2108' && in_array($tipoElemento, self::NON_PROC_2108_ALLOWED, true);
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array{rows: array<int, array<int, string>>, estado: string, accion: string, detalle: string, confianza: string, reglas: array<int, string>, matched_index: int|null, codigo_elemento: string, tipo_anterior: string, tipo_nuevo: string}
     */
    public function process(GlosaRecord $glosa, array $furips2Rows): array
    {
        $decision = $glosa->codigoGlosa === '2110'
            ? $this->resolveGlosa2110($glosa, $furips2Rows)
            : $this->resolveGlosa2108NonProc($glosa, $furips2Rows);

        $rowsOut = array_map(static fn (array $row): array => array_values($row), $furips2Rows);
        $codigoElemento = '';
        $tipoAnterior = '';

        if ($decision['matched_index'] !== null && isset($furips2Rows[$decision['matched_index']])) {
            $matchedRow = $furips2Rows[$decision['matched_index']];
            $codigoElemento = $this->parser->field($matchedRow, Furips2Schema::INDEX_CODIGO);
            $tipoAnterior = $this->parser->field($matchedRow, Furips2Schema::INDEX_TIPO);
        }

        if ($decision['accion'] === 'CAMBIAR_TIPO' && $decision['matched_index'] !== null && $decision['nuevo_tipo'] !== null) {
            $rowsOut[$decision['matched_index']][Furips2Schema::INDEX_TIPO] = $decision['nuevo_tipo'];
        }

        $detalle = $decision['motivo'];
        if ($decision['reglas'] !== []) {
            $detalle .= ' | Reglas: ' . implode(', ', $decision['reglas']);
        }

        return [
            'rows' => $rowsOut,
            'estado' => $decision['estado'],
            'accion' => $decision['accion'],
            'detalle' => $detalle,
            'confianza' => $decision['confianza'],
            'reglas' => $decision['reglas'],
            'matched_index' => $decision['matched_index'],
            'codigo_elemento' => $codigoElemento,
            'tipo_anterior' => $tipoAnterior,
            'tipo_nuevo' => (string) ($decision['nuevo_tipo'] ?? ''),
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array{estado: string, accion: string, nuevo_tipo: string|null, matched_index: int|null, motivo: string, confianza: string, reglas: array<int, string>}
     */
    private function resolveGlosa2110(GlosaRecord $glosa, array $furips2Rows): array
    {
        [$targetType, $typeRules, $confidence] = $this->inferTargetServiceType(
            (string) ($glosa->datosExtra['descripcion_elemento'] ?? ''),
            (string) ($glosa->datosExtra['tipo_elemento'] ?? ''),
            $glosa->descripcion,
        );

        if ($targetType === null) {
            return [
                'estado' => 'REQUIERE_REVISION',
                'accion' => 'TIPO_DESTINO_NO_INFERIBLE',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'No se pudo inferir con seguridad el tipo de servicio correcto.',
                'confianza' => 'baja',
                'reglas' => $typeRules,
            ];
        }

        [$index, $matchRules] = $this->matchCandidateLine($glosa, $furips2Rows, $targetType);
        if ($index === null) {
            return [
                'estado' => 'REQUIERE_REVISION',
                'accion' => 'SIN_MATCH_UNICO',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'No se pudo identificar una unica linea a corregir en FURIPS.',
                'confianza' => 'baja',
                'reglas' => array_merge($matchRules, $typeRules),
            ];
        }

        $currentType = $this->parser->field($furips2Rows[$index], Furips2Schema::INDEX_TIPO);
        if ($currentType === $targetType) {
            return [
                'estado' => 'SUBSANADO_FIRME',
                'accion' => 'SIN_CAMBIO_YA_CORRECTO',
                'nuevo_tipo' => $targetType,
                'matched_index' => $index,
                'motivo' => sprintf('La linea ya esta en el tipo correcto (%s).', $targetType),
                'confianza' => $confidence,
                'reglas' => array_merge($matchRules, $typeRules, ['TIPO_YA_CORRECTO']),
            ];
        }

        return [
            'estado' => 'SUBSANADO_FIRME',
            'accion' => 'CAMBIAR_TIPO',
            'nuevo_tipo' => $targetType,
            'matched_index' => $index,
            'motivo' => sprintf('Cambiar tipo de servicio de %s a %s.', $currentType, $targetType),
            'confianza' => $confidence,
            'reglas' => array_merge($matchRules, $typeRules),
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array{estado: string, accion: string, nuevo_tipo: string|null, matched_index: int|null, motivo: string, confianza: string, reglas: array<int, string>}
     */
    private function resolveGlosa2108NonProc(GlosaRecord $glosa, array $furips2Rows): array
    {
        $tipoElemento = $this->normalizeText((string) ($glosa->datosExtra['tipo_elemento'] ?? ''));
        if (!in_array($tipoElemento, self::NON_PROC_2108_ALLOWED, true)) {
            return [
                'estado' => 'REQUIERE_REVISION',
                'accion' => 'TIPO_ELEMENTO_NO_APLICA',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'Esta 2108 no corresponde a la ruta no quirurgica segura.',
                'confianza' => 'baja',
                'reglas' => ['RUTA_NO_QUIRURGICA_NO_APLICA'],
            ];
        }

        if ($this->requiresMoreSupports($glosa->descripcion)) {
            return [
                'estado' => 'NO_SUBSANABLE_AUTOMATICO',
                'accion' => 'REQUIERE_MAS_SOPORTES',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'La glosa solicita soportes adicionales distintos a la factura.',
                'confianza' => 'alta',
                'reglas' => ['GLOSA_PIDE_MAS_SOPORTES'],
            ];
        }

        if ($this->isTypeServiceIssue($glosa->descripcion)) {
            $decision = $this->resolveGlosa2110($glosa, $furips2Rows);
            $decision['reglas'] = array_merge(['2108_REDIRIGIDA_A_CAMBIO_TIPO'], $decision['reglas']);

            return $decision;
        }

        [$targetType, $typeRules, $confidence] = $this->inferTargetServiceType(
            (string) ($glosa->datosExtra['descripcion_elemento'] ?? ''),
            (string) ($glosa->datosExtra['tipo_elemento'] ?? ''),
            $glosa->descripcion,
        );

        if ($targetType === null) {
            return [
                'estado' => 'REQUIERE_REVISION',
                'accion' => 'TIPO_DESTINO_NO_INFERIBLE',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'No se pudo inferir el tipo destino solo con factura.',
                'confianza' => 'baja',
                'reglas' => $typeRules,
            ];
        }

        [$index, $matchRules] = $this->matchCandidateLine($glosa, $furips2Rows, $targetType);
        if ($index === null) {
            return [
                'estado' => 'REQUIERE_REVISION',
                'accion' => 'SIN_MATCH_UNICO',
                'nuevo_tipo' => null,
                'matched_index' => null,
                'motivo' => 'No se pudo identificar una unica linea del item en FURIPS.',
                'confianza' => 'baja',
                'reglas' => array_merge($matchRules, $typeRules),
            ];
        }

        $currentType = $this->parser->field($furips2Rows[$index], Furips2Schema::INDEX_TIPO);
        if ($currentType === $targetType) {
            return [
                'estado' => 'SUBSANADO_FIRME',
                'accion' => 'SIN_CAMBIO_YA_CORRECTO',
                'nuevo_tipo' => $targetType,
                'matched_index' => $index,
                'motivo' => sprintf('La linea ya esta en el tipo correcto (%s).', $targetType),
                'confianza' => $confidence,
                'reglas' => array_merge($matchRules, $typeRules, ['TIPO_YA_CORRECTO']),
            ];
        }

        return [
            'estado' => 'SUBSANADO_FIRME',
            'accion' => 'CAMBIAR_TIPO',
            'nuevo_tipo' => $targetType,
            'matched_index' => $index,
            'motivo' => sprintf('2108 no quirurgica resuelta como cambio de tipo %s -> %s.', $currentType, $targetType),
            'confianza' => $confidence,
            'reglas' => array_merge($matchRules, $typeRules, ['2108_NO_QUIRURGICA_POR_FACTURA']),
        ];
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array{0: int|null, 1: array<int, string>}
     */
    private function matchCandidateLine(GlosaRecord $glosa, array $furips2Rows, ?string $targetType = null): array
    {
        $invoiceRows = $this->invoiceRows($furips2Rows, $glosa->factura);
        $logs = [];
        if ($invoiceRows === []) {
            return [null, ['No hay lineas de esa factura en FURIPS.']];
        }

        $code = trim((string) ($glosa->datosExtra['codigo_elemento'] ?? ''));
        $description = $this->normalizeText((string) ($glosa->datosExtra['descripcion_elemento'] ?? ''));
        $valorGlosado = $this->toFloat($glosa->datosExtra['valor_glosado'] ?? null);
        $cantidadGlosada = $this->toFloat($glosa->datosExtra['cantidad_reclamada'] ?? null);
        $sourceType = $this->inferReportedServiceType($glosa->datosExtra['tipo_elemento'] ?? '');

        $exactValue = function (array $row) use ($valorGlosado): bool {
            if ($valorGlosado === null) {
                return true;
            }

            return abs($this->rowTotal($row) - $valorGlosado) < 0.01;
        };

        $resolveMultiple = function (array $candidates, string $baseRule) use ($cantidadGlosada, $sourceType, $targetType): array {
            if (count($candidates) === 1) {
                return [$candidates[0][0], [$baseRule]];
            }

            if (count($candidates) > 1) {
                [$index, $extraRules] = $this->disambiguateCandidates($candidates, $cantidadGlosada, $sourceType, $targetType);
                if ($index !== null) {
                    return [$index, array_merge([$baseRule], $extraRules)];
                }
            }

            return [null, []];
        };

        if ($code !== '') {
            $candidates = array_values(array_filter($invoiceRows, fn (array $item): bool => $this->parser->field($item[1], Furips2Schema::INDEX_CODIGO) === $code && $exactValue($item[1])));
            [$index, $rules] = $resolveMultiple($candidates, 'MATCH_CODIGO_Y_VALOR');
            if ($index !== null) {
                return [$index, $rules === [] ? ['MATCH_CODIGO_Y_VALOR'] : $rules];
            }
            if (count($candidates) > 1) {
                $logs[] = 'Multiples lineas con mismo codigo y valor.';
            }
        }

        if ($description !== '') {
            $candidates = array_values(array_filter($invoiceRows, fn (array $item): bool => $this->normalizeText($this->parser->field($item[1], Furips2Schema::INDEX_DESCRIPCION)) === $description && $exactValue($item[1])));
            [$index, $rules] = $resolveMultiple($candidates, 'MATCH_DESCRIPCION_Y_VALOR');
            if ($index !== null) {
                return [$index, $rules === [] ? ['MATCH_DESCRIPCION_Y_VALOR'] : $rules];
            }
            if (count($candidates) > 1) {
                $logs[] = 'Multiples lineas con misma descripcion y valor.';
            }
        }

        if ($code !== '') {
            $candidates = array_values(array_filter($invoiceRows, fn (array $item): bool => $this->parser->field($item[1], Furips2Schema::INDEX_CODIGO) === $code));
            [$index, $rules] = $resolveMultiple($candidates, 'MATCH_CODIGO');
            if ($index !== null) {
                return [$index, $rules === [] ? ['MATCH_CODIGO'] : $rules];
            }
            if (count($candidates) > 1) {
                $logs[] = 'Multiples lineas con mismo codigo.';
            }
        }

        if ($description !== '') {
            $candidates = array_values(array_filter($invoiceRows, fn (array $item): bool => $this->normalizeText($this->parser->field($item[1], Furips2Schema::INDEX_DESCRIPCION)) === $description));
            [$index, $rules] = $resolveMultiple($candidates, 'MATCH_DESCRIPCION');
            if ($index !== null) {
                return [$index, $rules === [] ? ['MATCH_DESCRIPCION'] : $rules];
            }
            if (count($candidates) > 1) {
                $logs[] = 'Multiples lineas con misma descripcion.';
            }
        }

        return [null, $logs === [] ? ['No hubo match unico.'] : $logs];
    }

    /**
     * @param array<int, array{0:int,1:array<int,string>}> $candidates
     * @return array{0: int|null, 1: array<int, string>}
     */
    private function disambiguateCandidates(array $candidates, ?float $cantidadGlosada, ?string $sourceType, ?string $targetType): array
    {
        $rules = [];
        $current = $candidates;

        if ($cantidadGlosada !== null) {
            $byQuantity = array_values(array_filter($current, fn (array $item): bool => abs($this->rowQuantity($item[1]) - $cantidadGlosada) < 0.01));
            if (count($byQuantity) === 1) {
                return [$byQuantity[0][0], ['MATCH_CANTIDAD']];
            }
            if ($byQuantity !== []) {
                $current = $byQuantity;
                $rules[] = 'FILTRADO_POR_CANTIDAD';
            }
        }

        if ($sourceType !== null) {
            $bySourceType = array_values(array_filter($current, fn (array $item): bool => $this->parser->field($item[1], Furips2Schema::INDEX_TIPO) === $sourceType));
            if (count($bySourceType) === 1) {
                return [$bySourceType[0][0], array_merge($rules, ['MATCH_TIPO_REPORTADO'])];
            }
            if ($bySourceType !== []) {
                $current = $bySourceType;
                $rules[] = 'PRIORIZAR_TIPO_REPORTADO';
            }
        }

        if ($targetType !== null) {
            $byPendingType = array_values(array_filter($current, fn (array $item): bool => $this->parser->field($item[1], Furips2Schema::INDEX_TIPO) !== $targetType));
            if (count($byPendingType) === 1) {
                return [$byPendingType[0][0], array_merge($rules, ['MATCH_TIPO_AUN_NO_CORREGIDO'])];
            }
            if ($byPendingType !== []) {
                $current = $byPendingType;
                $rules[] = 'PRIORIZAR_TIPO_AUN_NO_CORREGIDO';
            }
        }

        if ($this->allCandidatesEquivalent($current)) {
            return [$current[0][0], array_merge($rules, ['MATCH_PRIMERA_OCURRENCIA_EQUIVALENTE'])];
        }

        return [null, $rules];
    }

    /**
     * @param array<int, array{0:int,1:array<int,string>}> $candidates
     */
    private function allCandidatesEquivalent(array $candidates): bool
    {
        if ($candidates === []) {
            return false;
        }

        $signatures = [];
        foreach ($candidates as [$index, $row]) {
            $signatures[] = implode('|', [
                $this->parser->field($row, Furips2Schema::INDEX_TIPO),
                $this->parser->field($row, Furips2Schema::INDEX_CODIGO),
                $this->normalizeText($this->parser->field($row, Furips2Schema::INDEX_DESCRIPCION)),
                $this->parser->field($row, Furips2Schema::INDEX_CANTIDAD),
                $this->parser->field($row, Furips2Schema::INDEX_VALOR_UNITARIO),
                $this->parser->field($row, Furips2Schema::INDEX_VALOR_TOTAL),
                $this->parser->field($row, Furips2Schema::INDEX_VALOR_RECLAMADO),
            ]);
        }

        return count(array_unique($signatures)) === 1;
    }

    /**
     * @param array<int, array<int, string>> $furips2Rows
     * @return array<int, array{0:int,1:array<int,string>}>
     */
    private function invoiceRows(array $furips2Rows, string $factura): array
    {
        $facturaNormalizada = trim($factura);
        $rows = [];

        foreach ($furips2Rows as $index => $row) {
            if ($this->parser->field($row, Furips2Schema::INDEX_FACTURA) === $facturaNormalizada) {
                $rows[] = [$index, $row];
            }
        }

        return $rows;
    }

    /**
     * @return array{0:string|null,1:array<int,string>,2:string}
     */
    private function inferTargetServiceType(string $itemDescription, string $tipoElemento = '', string $glosaDescription = ''): array
    {
        $description = $this->normalizeText($itemDescription);
        $tipoExcel = $this->normalizeText($tipoElemento);

        if ($this->hasAny($description, self::TYPE4_PATTERNS)) {
            return ['4', ['TIPO_4_POR_TRANSPORTE_SECUNDARIO'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE3_PATTERNS)) {
            return ['3', ['TIPO_3_POR_TRANSPORTE_PRIMARIO'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE5_PATTERNS)) {
            return ['5', ['TIPO_5_POR_NUTRICION'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE6_PATTERNS)) {
            return ['6', ['TIPO_6_POR_DISPOSITIVO'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE7_PATTERNS)) {
            return ['7', ['TIPO_7_POR_OSTEOSINTESIS_REAL'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE1_PATTERNS)) {
            return ['1', ['TIPO_1_POR_MEDICAMENTO'], 'alta'];
        }
        if ($this->hasAny($description, self::TYPE2_PATTERNS)) {
            return ['2', ['TIPO_2_POR_PROCEDIMIENTO'], 'media'];
        }
        if ($this->hasAny($description, self::TYPE8_PATTERNS)) {
            return ['8', ['TIPO_8_POR_TEXTO_EXPLICITO'], 'media'];
        }

        $tipoMap = [
            'MEDICAMENTOS' => '1',
            'MEDICAMENTO' => '1',
            'DISPOSITIVOS MEDICOS' => '6',
            'DISPOSITIVO MEDICO' => '6',
            'MATERIAL DE OSTEOSINTESIS' => '7',
            'OSTEOSINTESIS' => '7',
            'PROCEDIMIENTOS' => '2',
            'PROCEDIMIENTO' => '2',
            'TRANSPORTE PRIMARIO' => '3',
            'TRANSPORTE SECUNDARIO' => '4',
            'NO INCLUIDO MANUAL TARIFARIO' => '8',
        ];

        if (isset($tipoMap[$tipoExcel])) {
            return [$tipoMap[$tipoExcel], ['TIPO_POR_EXCEL_COMO_FALLBACK'], 'media'];
        }

        if (in_array($tipoExcel, ['INSUMO', 'INSUMOS'], true)) {
            return [null, ['INSUMO_NO_SE_ASIGNA_A_5_SIN_NUTRICION'], 'baja'];
        }

        return [null, [], 'baja'];
    }

    private function inferReportedServiceType(mixed $tipoElemento): ?string
    {
        $tipoExcel = $this->normalizeText((string) $tipoElemento);
        $tipoMap = [
            'MEDICAMENTOS' => '1',
            'MEDICAMENTO' => '1',
            'PROCEDIMIENTOS' => '2',
            'PROCEDIMIENTO' => '2',
            'TRANSPORTE PRIMARIO' => '3',
            'TRANSPORTE SECUNDARIO' => '4',
            'INSUMO' => '5',
            'INSUMOS' => '5',
            'DISPOSITIVOS MEDICOS' => '6',
            'DISPOSITIVO MEDICO' => '6',
            'MATERIAL DE OSTEOSINTESIS' => '7',
            'OSTEOSINTESIS' => '7',
            'NO INCLUIDO MANUAL TARIFARIO' => '8',
        ];

        return $tipoMap[$tipoExcel] ?? null;
    }

    private function requiresMoreSupports(string $descripcionGlosa): bool
    {
        return $this->hasAny($this->normalizeText($descripcionGlosa), self::EXTERNAL_SUPPORT_PATTERNS);
    }

    private function isTypeServiceIssue(string $descripcionGlosa): bool
    {
        return $this->hasAny($this->normalizeText($descripcionGlosa), self::TYPE_SERVICE_PATTERNS);
    }

    /**
     * @param array<int, string> $patterns
     */
    private function hasAny(string $text, array $patterns): bool
    {
        foreach ($patterns as $pattern) {
            if (preg_match('/' . $pattern . '/i', $text) === 1) {
                return true;
            }
        }

        return false;
    }

    /**
     * @param array<int, string> $row
     */
    private function rowTotal(array $row): float
    {
        foreach ([Furips2Schema::INDEX_VALOR_RECLAMADO, Furips2Schema::INDEX_VALOR_TOTAL] as $index) {
            $value = $this->toFloat($this->parser->field($row, $index));
            if ($value !== null) {
                return $value;
            }
        }

        return 0.0;
    }

    /**
     * @param array<int, string> $row
     */
    private function rowQuantity(array $row): float
    {
        return $this->toFloat($this->parser->field($row, Furips2Schema::INDEX_CANTIDAD)) ?? 0.0;
    }

    private function toFloat(mixed $value): ?float
    {
        $normalized = trim((string) ($value ?? ''));
        if ($normalized === '') {
            return null;
        }

        return is_numeric($normalized) ? (float) $normalized : null;
    }

    private function normalizeText(string $value): string
    {
        $text = strtoupper($value);
        $converted = iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $text);
        if ($converted !== false) {
            $text = $converted;
        }

        $text = preg_replace('/[^A-Z0-9 ]+/', ' ', $text) ?? $text;
        $text = preg_replace('/\s+/', ' ', $text) ?? $text;

        return trim($text);
    }
}