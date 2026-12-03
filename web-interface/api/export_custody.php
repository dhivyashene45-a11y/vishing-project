<?php
// api/export_custody.php - Chain of Custody Audit Log Exporter
require_once '../config.php';
require_once '../data/cases.php';
checkInvestigatorAuth();

$case_id = $_GET['id'] ?? 'VF-2026-0041';
$case = getCase($case_id);

$exportData = [
    'export_metadata' => [
        'generated_at' => gmdate('Y-m-d\TH:i:s\Z'),
        'exported_by'   => $_SESSION['user'] ?? 'INV-001',
        'standard'      => 'ISO/IEC 27037 / ACPO Guidelines',
    ],
    'case_details' => [
        'case_id'          => $case['case_id'],
        'call_id'          => $case['call_id'],
        'phone_number'     => $case['phone_number'],
        'status'           => $case['status'],
        'sealed'           => $case['sealed'],
        'audio_hash'       => $case['audio_hash'],
        'last_accessed_by' => $case['last_accessed_by'],
        'last_accessed_at' => $case['last_accessed_at'],
    ],
    'custody_chain' => $case['custody_chain']
];

header('Content-Type: application/json');
header('Content-Disposition: attachment; filename="Custody_Log_' . urlencode($case['case_id']) . '.json"');
header('Cache-Control: private, max-age=0, must-revalidate');

echo json_encode($exportData, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
exit;