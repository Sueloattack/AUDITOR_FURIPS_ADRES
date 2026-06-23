<?php

$data = json_decode(file_get_contents('storage/app/private/jobs/records/0b83eee1.json'), true);

echo "Job: " . $data['job_id'] . "\n";
echo "Status: " . $data['status'] . "\n";

$reconditioned = $data['preprocess_result'] ?? [];
$resumenControl = $reconditioned['resumen_control'] ?? [];
echo "Glosas totales excel: " . ($resumenControl['glosas_totales_excel'] ?? 0) . "\n";
echo "Glosas a manejar: " . ($resumenControl['glosas_a_manejar'] ?? 0) . "\n";
echo "Facturas a manejar: " . ($resumenControl['facturas_a_manejar'] ?? 0) . "\n";
echo "Facturas excluidas: " . ($resumenControl['facturas_excluidas'] ?? 0) . "\n";

$guardrail = $reconditioned['guardrail_economico'] ?? [];
echo "Guardrail OK: " . ($guardrail['ok'] ? 'true' : 'false') . "\n";
echo "Guardrail Revertido: " . ($guardrail['revertido'] ? 'true' : 'false') . "\n";
echo "Facturas con diferencia: " . ($guardrail['facturas_con_diferencia'] ?? 0) . "\n";
echo "Facturas revertidas: " . ($guardrail['facturas_revertidas'] ?? 0) . "\n";

if (isset($guardrail['detalle'])) {
    $revertedCount = 0;
    foreach ($guardrail['detalle'] as $factura => $det) {
        if ($det['revertido']) {
            $revertedCount++;
            if ($revertedCount <= 10) {
                echo "Reverted factura $factura: {$det['motivo']}\n";
            }
        }
    }
    echo "Total reverted facturas detail count: $revertedCount\n";
}
