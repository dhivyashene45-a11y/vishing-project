<?php
// New flagged calls, for the pop-up messages.
require_once 'config.php';
header('Content-Type: application/json');
if (($_SESSION['investigator_logged_in'] ?? false) !== true
    || time() >= ($_SESSION['investigator_token_expires'] ?? 0)) {
    echo json_encode(['status' => 'unauthorized']);
    exit;
}
$alerts = array_map(fn($c) => [
    'id' => $c['doc_id'], 'userEmail' => $c['userEmail'],
    'phoneNumber' => $c['phone'], 'timestamp' => $c['timestamp'],
], getForensicCalls('All users', true));
echo json_encode(['new_alerts' => $alerts]);
