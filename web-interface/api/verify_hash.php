<?php
// The stored hash of one call. A file is compared with it on live_verify.php.
require_once '../config.php';
checkInvestigatorAuth();
header('Content-Type: application/json');
$case = getCase($_GET['id'] ?? $_POST['case_id'] ?? '');
if (!$case) {
    http_response_code(404);
    echo json_encode(['status' => 'ERROR', 'message' => 'Case not found.']);
    exit;
}
echo json_encode([
    'status'      => $case['audio_hash'] ? 'HASH STORED' : 'NO HASH',
    'case_id'     => $case['case_id'],
    'stored_hash' => $case['audio_hash'],
    'verified'    => null,
    'message'     => $case['audio_hash'] ? 'Compare the audio file on the Hash Check page.' : 'No hash',
]);
