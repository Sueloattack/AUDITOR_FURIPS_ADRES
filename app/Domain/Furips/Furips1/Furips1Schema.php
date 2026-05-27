<?php

declare(strict_types=1);

namespace App\Domain\Furips\Furips1;

use App\Domain\Furips\ValueObjects\FieldDefinition;
use App\Shared\Enums\FieldType;

final class Furips1Schema
{
    public const INDEX_FACTURA = 2;
    public const INDEX_FECHA_EGRESO = 81;
    public const COLUMN_COUNT = 102;

    /**
     * @return array<int, FieldDefinition>
     */
    public static function definitions(): array
    {
        static $definitions = null;

        if ($definitions !== null) {
            return $definitions;
        }

        $definitions = [
            0 => new FieldDefinition('numero_radicado_anterior', 10, FieldType::Alphanumeric),
            1 => new FieldDefinition('rgo_respuesta_glosa', 1, FieldType::Numeric),
            2 => new FieldDefinition('numero_factura', 20, FieldType::Alphanumeric),
            3 => new FieldDefinition('numero_consecutivo_reclamacion', 12, FieldType::Numeric),
            4 => new FieldDefinition('codigo_habilitacion_prestador', 12, FieldType::Numeric),
            5 => new FieldDefinition('primer_apellido_victima', 20, FieldType::Alphanumeric),
            6 => new FieldDefinition('segundo_apellido_victima', 30, FieldType::Alphanumeric),
            7 => new FieldDefinition('primer_nombre_victima', 20, FieldType::Alphanumeric),
            8 => new FieldDefinition('segundo_nombre_victima', 30, FieldType::Alphanumeric),
            9 => new FieldDefinition('tipo_documento_victima', 2, FieldType::Alphanumeric),
            10 => new FieldDefinition('numero_documento_victima', 16, FieldType::Alphanumeric),
            11 => new FieldDefinition('fecha_nacimiento_victima', 10, FieldType::Date),
            12 => new FieldDefinition('fecha_fallecimiento', 10, FieldType::Date),
            13 => new FieldDefinition('sexo_victima', 1, FieldType::Alphanumeric),
            14 => new FieldDefinition('direccion_residencia_victima', 100, FieldType::Alphanumeric),
            15 => new FieldDefinition('cod_departamento_residencia_victima', 2, FieldType::Numeric),
            16 => new FieldDefinition('cod_municipio_residencia_victima', 3, FieldType::Numeric),
            17 => new FieldDefinition('telefono_victima', 10, FieldType::Alphanumeric),
            18 => new FieldDefinition('condicion_victima', 1, FieldType::Numeric),
            19 => new FieldDefinition('naturaleza_evento', 2, FieldType::Numeric),
            20 => new FieldDefinition('descripcion_otro_evento', 25, FieldType::Alphanumeric),
            21 => new FieldDefinition('direccion_ocurrencia_evento', 100, FieldType::Alphanumeric),
            22 => new FieldDefinition('fecha_ocurrencia_evento', 10, FieldType::Date),
            23 => new FieldDefinition('hora_ocurrencia_evento', 5, FieldType::Time),
            24 => new FieldDefinition('cod_departamento_ocurrencia_evento', 2, FieldType::Numeric),
            25 => new FieldDefinition('cod_municipio_ocurrencia_evento', 3, FieldType::Numeric),
            26 => new FieldDefinition('zona_ocurrencia_evento', 1, FieldType::Alphanumeric),
            27 => new FieldDefinition('estado_aseguramiento', 1, FieldType::Numeric),
            28 => new FieldDefinition('marca_vehiculo', 15, FieldType::Alphanumeric),
            29 => new FieldDefinition('placa_vehiculo', 10, FieldType::Alphanumeric),
            30 => new FieldDefinition('tipo_vehiculo', 1, FieldType::Numeric),
            31 => new FieldDefinition('codigo_aseguradora', 6, FieldType::Numeric),
            32 => new FieldDefinition('numero_poliza_soat', 20, FieldType::Alphanumeric),
            33 => new FieldDefinition('fecha_inicio_vigencia_poliza', 10, FieldType::Date),
            34 => new FieldDefinition('fecha_final_vigencia_poliza', 10, FieldType::Date),
            35 => new FieldDefinition('numero_radicado_siras', 20, FieldType::Alphanumeric),
            36 => new FieldDefinition('cobro_agotamiento_tope', 1, FieldType::Numeric),
            37 => new FieldDefinition('cod_cups_hospitalizacion', 6, FieldType::Alphanumeric),
            38 => new FieldDefinition('complejidad_procedimiento_quirurgico', 1, FieldType::Numeric),
            39 => new FieldDefinition('cod_cups_quirurgico_principal', 6, FieldType::Alphanumeric),
            40 => new FieldDefinition('cod_cups_quirurgico_secundario', 6, FieldType::Alphanumeric),
            41 => new FieldDefinition('se_presto_servicio_uci', 1, FieldType::Numeric),
            42 => new FieldDefinition('dias_uci_reclamados', 2, FieldType::Numeric),
            43 => new FieldDefinition('tipo_documento_propietario', 2, FieldType::Alphanumeric),
            44 => new FieldDefinition('numero_documento_propietario', 16, FieldType::Alphanumeric),
            45 => new FieldDefinition('primer_apellido_propietario', 40, FieldType::Alphanumeric),
            46 => new FieldDefinition('segundo_apellido_propietario', 30, FieldType::Alphanumeric),
            47 => new FieldDefinition('primer_nombre_propietario', 20, FieldType::Alphanumeric),
            48 => new FieldDefinition('segundo_nombre_propietario', 30, FieldType::Alphanumeric),
            49 => new FieldDefinition('direccion_residencia_propietario', 200, FieldType::Alphanumeric),
            50 => new FieldDefinition('telefono_propietario', 10, FieldType::Alphanumeric),
            51 => new FieldDefinition('cod_departamento_propietario', 2, FieldType::Numeric),
            52 => new FieldDefinition('cod_municipio_propietario', 3, FieldType::Numeric),
            53 => new FieldDefinition('primer_apellido_conductor', 20, FieldType::Alphanumeric),
            54 => new FieldDefinition('segundo_apellido_conductor', 30, FieldType::Alphanumeric),
            55 => new FieldDefinition('primer_nombre_conductor', 20, FieldType::Alphanumeric),
            56 => new FieldDefinition('segundo_nombre_conductor', 30, FieldType::Alphanumeric),
            57 => new FieldDefinition('tipo_documento_conductor', 2, FieldType::Alphanumeric),
            58 => new FieldDefinition('numero_documento_conductor', 16, FieldType::Alphanumeric),
            59 => new FieldDefinition('direccion_residencia_conductor', 200, FieldType::Alphanumeric),
            60 => new FieldDefinition('cod_departamento_conductor', 2, FieldType::Numeric),
            61 => new FieldDefinition('cod_municipio_conductor', 3, FieldType::Numeric),
            62 => new FieldDefinition('telefono_conductor', 10, FieldType::Alphanumeric),
            63 => new FieldDefinition('tipo_referencia', 1, FieldType::Numeric),
            64 => new FieldDefinition('fecha_remision', 10, FieldType::Date),
            65 => new FieldDefinition('hora_salida', 5, FieldType::Time),
            66 => new FieldDefinition('codigo_habilitacion_remite', 12, FieldType::Numeric),
            67 => new FieldDefinition('profesional_remite', 60, FieldType::Alphanumeric),
            68 => new FieldDefinition('cargo_persona_remite', 30, FieldType::Alphanumeric),
            69 => new FieldDefinition('fecha_aceptacion', 10, FieldType::Date),
            70 => new FieldDefinition('hora_aceptacion', 5, FieldType::Time),
            71 => new FieldDefinition('codigo_habilitacion_recibe', 12, FieldType::Numeric),
            72 => new FieldDefinition('profesional_recibe', 60, FieldType::Alphanumeric),
            73 => new FieldDefinition('placa_ambulancia_interinstitucional', 6, FieldType::Alphanumeric),
            74 => new FieldDefinition('placa_ambulancia_primario', 6, FieldType::Alphanumeric),
            75 => new FieldDefinition('transporte_desde', 40, FieldType::Alphanumeric),
            76 => new FieldDefinition('transporte_hasta', 40, FieldType::Alphanumeric),
            77 => new FieldDefinition('tipo_servicio_transporte', 1, FieldType::Numeric),
            78 => new FieldDefinition('zona_recoge_victima', 1, FieldType::Alphanumeric),
            79 => new FieldDefinition('fecha_ingreso', 10, FieldType::Date),
            80 => new FieldDefinition('hora_ingreso', 5, FieldType::Time),
            81 => new FieldDefinition('fecha_egreso', 10, FieldType::Date),
            82 => new FieldDefinition('hora_egreso', 5, FieldType::Time),
            83 => new FieldDefinition('cod_dx_principal_ingreso', 4, FieldType::Alphanumeric),
            84 => new FieldDefinition('cod_dx_asociado1_ingreso', 4, FieldType::Alphanumeric),
            85 => new FieldDefinition('cod_dx_asociado2_ingreso', 4, FieldType::Alphanumeric),
            86 => new FieldDefinition('cod_dx_principal_egreso', 4, FieldType::Alphanumeric),
            87 => new FieldDefinition('cod_dx_asociado1_egreso', 4, FieldType::Alphanumeric),
            88 => new FieldDefinition('cod_dx_asociado2_egreso', 4, FieldType::Alphanumeric),
            89 => new FieldDefinition('primer_apellido_medico', 20, FieldType::Alphanumeric),
            90 => new FieldDefinition('segundo_apellido_medico', 30, FieldType::Alphanumeric),
            91 => new FieldDefinition('primer_nombre_medico', 20, FieldType::Alphanumeric),
            92 => new FieldDefinition('segundo_nombre_medico', 30, FieldType::Alphanumeric),
            93 => new FieldDefinition('tipo_documento_medico', 2, FieldType::Alphanumeric),
            94 => new FieldDefinition('numero_documento_medico', 16, FieldType::Alphanumeric),
            95 => new FieldDefinition('numero_registro_medico', 16, FieldType::Alphanumeric),
            96 => new FieldDefinition('total_facturado_quirurgicos', 15, FieldType::Numeric),
            97 => new FieldDefinition('total_reclamado_quirurgicos', 15, FieldType::Numeric),
            98 => new FieldDefinition('total_facturado_transporte', 15, FieldType::Numeric),
            99 => new FieldDefinition('total_reclamado_transporte', 15, FieldType::Numeric),
            100 => new FieldDefinition('manifestacion_servicios_habilitados', 3, FieldType::Numeric),
            101 => new FieldDefinition('descripcion_evento', 1000, FieldType::Alphanumeric),
        ];

        return $definitions;
    }

    public static function fieldName(int $index): string
    {
        return self::definitions()[$index]?->name ?? sprintf('campo_desconocido_%d', $index);
    }

    public static function maxLength(int $index): int
    {
        return self::definitions()[$index]?->maxLength ?? 50;
    }

    public static function extractDischargeYear(?string $value): ?string
    {
        $normalized = trim((string) $value);
        if ($normalized === '') {
            return null;
        }

        foreach (['/', '-'] as $separator) {
            if (!str_contains($normalized, $separator)) {
                continue;
            }

            $parts = explode($separator, $normalized);
            if (count($parts) !== 3) {
                continue;
            }

            if (strlen($parts[2]) === 4) {
                return $parts[2];
            }

            if (strlen($parts[0]) === 4) {
                return $parts[0];
            }
        }

        $digitsOnly = preg_replace('/\D+/', '', $normalized) ?? '';
        if (strlen($digitsOnly) !== 8) {
            return null;
        }

        if (str_starts_with($digitsOnly, '20') || str_starts_with($digitsOnly, '19')) {
            return substr($digitsOnly, 0, 4);
        }

        return substr($digitsOnly, -4);
    }
}