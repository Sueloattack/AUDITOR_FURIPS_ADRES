<?php
$files = glob('storage/app/private/jobs/records/*.json');
usort($files, function($a, $b) {
    return filemtime($b) - filemtime($a);
});

echo "Most recent jobs:\n";
foreach (array_slice($files, 0, 5) as $file) {
    $data = json_decode(file_get_contents($file), true);
    echo "Job ID: " . $data['job_id'] . "\n";
    echo "Status: " . $data['status'] . "\n";
    echo "Created At: " . ($data['created_at'] ?? 'N/D') . "\n";
    echo "Excel path: " . ($data['paths']['excel'] ?? 'N/D') . "\n";
    if (isset($data['preprocess_result']['resumen_control'])) {
        echo "  Glosas Totales Excel: " . $data['preprocess_result']['resumen_control']['glosas_totales_excel'] . "\n";
        echo "  Facturas a Manejar: " . $data['preprocess_result']['resumen_control']['facturas_a_manejar'] . "\n";
    } else {
        echo "  No preprocess result.\n";
    }
    echo "  Logs count: " . (isset($data['logs']) ? count($data['logs']) : 0) . "\n";
    if (isset($data['logs']) && count($data['logs']) > 0) {
        echo "  Last Log: " . end($data['logs'])['mensaje'] . "\n";
    }
    echo "---------------------------------\n";
}
