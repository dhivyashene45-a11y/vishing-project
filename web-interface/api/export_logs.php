<?php
require_once '../config.php';
checkInvestigatorAuth();
$userEmail = $_GET['user_email'] ?? 'All users';
$calls = getForensicCalls($userEmail, false);
if (!empty($GLOBALS['backend_error'])) {
    http_response_code(502);
    exit(htmlspecialchars($GLOBALS['backend_error']));
}
header('Content-Type: text/csv');
header('Content-Disposition: attachment; filename="call_logs_' . substr(showUnixTime(time()), 0, 10) . '.csv"');
$out = fopen('php://output', 'w');
// A leading ' stops a spreadsheet from running text as a formula.
$safe = fn($v) => preg_match('/^[=+\-@]/', (string)$v) ? "'" . $v : $v;
$line = fn($row) => fputcsv($out, array_map($safe, $row), ',', '"', '');
$line(['Case', 'User', 'Caller', 'Time (MYT)', 'Time (UTC)', 'Channel', 'Verdict', 'Risk %', 'Model', 'SHA-256']);
foreach ($calls as $c) {
    $line([$c['case_id'], $c['userEmail'], $c['is_spoofed'] ? $c['phone'] : maskNumber($c['phone']), $c['timestamp'], $c['timestamp_utc'] ?? '',
           $c['channel'], $c['verdict'], $c['risk'] ?? '', $c['model_version'] ?? '', showHash($c['audio_hash'])]);
}
