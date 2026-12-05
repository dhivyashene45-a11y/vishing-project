<?php
require_once '../config.php';
checkInvestigatorAuth();
$c = getCase($_GET['id'] ?? '');
if (!$c) {
    http_response_code(404);
    exit('Case not found.');
}
$rows = '';
foreach ([
    'User' => $c['userEmail'],
    'Caller' => ($c['is_spoofed'] ? $c['phone'] : maskNumber($c['phone'])) . numberBadge($c),
    'Time' => $c['timestamp'], 'Stored time (UTC)' => $c['timestamp_utc'] ?? '—', 'Channel' => $c['channel'], 'Verdict' => $c['verdict'],
    'Peak AI-voice risk' => showRisk($c['risk']), 'Checks made' => $c['analyses'] ?? '—',
    'Model' => $c['model_version'] ?? '—', 'Calibration' => $c['calibration_profile'] ?? '—',
    'Reason' => $c['reason'] ?: '—', 'SHA-256' => showHash($c['audio_hash']),
    'Custody events' => 'None recorded',
] as $label => $value) {
    $rows .= '<tr><th>' . $label . '</th><td>' . htmlspecialchars((string)$value) . '</td></tr>';
}
$html = '<html><head><meta charset="UTF-8"><style>body{font-family:"DejaVu Sans",Arial;font-size:12px}'
    . 'table{width:100%;border-collapse:collapse}th,td{border:1px solid #ccc;padding:8px;text-align:left;word-break:break-all}'
    . 'th{width:30%}</style></head><body><h1>Call report ' . htmlspecialchars($c['case_id']) . '</h1><p>Made '
    . showUnixTime(time()) . ' by ' . htmlspecialchars($_SESSION['investigator_email']) . '</p><table>' . $rows
    . '</table></body></html>';
$name = 'Report_' . $c['case_id'];
$autoload = __DIR__ . '/../vendor/autoload.php';
if (file_exists($autoload)) {
    require_once $autoload;
    $pdf = new \Dompdf\Dompdf();
    $pdf->loadHtml($html);
    $pdf->setPaper('A4');
    $pdf->render();
    header('Content-Type: application/pdf');
    header("Content-Disposition: attachment; filename=\"$name.pdf\"");
    echo $pdf->output();
} else {
    header("Content-Disposition: attachment; filename=\"$name.html\"");
    echo $html;
}
