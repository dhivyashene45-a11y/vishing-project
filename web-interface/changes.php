<?php
// changes.php - live.js asks every 20 s "did anything change since seq X?". The backend answers from
// its Firestore listeners' memory (no Firestore read). A short request: php -S serves one request at
// a time on Windows, so nothing may stay open here (the old SSE stream in events.php held the only
// worker and every other page waited behind it). The investigator's token stays in the PHP session.
require_once 'config.php';
header('Content-Type: application/json');
header('Cache-Control: no-store');

if (($_SESSION['investigator_logged_in'] ?? false) !== true
    || time() >= ($_SESSION['investigator_token_expires'] ?? 0)) {
    http_response_code(401);
    echo json_encode(['error' => 'not logged in']);
    exit;
}
$token = $_SESSION['investigator_id_token'] ?? '';
session_write_close();                       // do not hold the session lock

$since = filter_var($_GET['since'] ?? -1, FILTER_VALIDATE_INT, ['options' => ['default' => -1]]);
$ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/changes?since=' . $since);
curl_setopt_array($ch, [
    CURLOPT_HTTPHEADER     => ['Authorization: Bearer ' . $token],
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_CONNECTTIMEOUT => 2,
    CURLOPT_TIMEOUT        => 5,
]);
$body = curl_exec($ch);
$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);
if ($status !== 200 || !is_array($data = json_decode((string)$body, true))) {
    http_response_code(502);                 // live.js shows "Offline" and refreshes every 60 s
    echo json_encode(['error' => 'backend', 'status' => $status]);
    exit;
}
echo json_encode(['seq' => (int)$data['seq'], 'topics' => array_values((array)$data['topics']),
    'reset' => (bool)$data['reset'], 'live' => (bool)($data['live'] ?? false)]);
