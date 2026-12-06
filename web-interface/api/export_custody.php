<?php
// One case as a ZIP: calls.csv, calls.json, custody.json + manifest.json with the SHA-256 of each file.
require_once '../config.php';
checkInvestigatorAuth();
$id = strtoupper(trim((string)($_GET['id'] ?? '')));
if (!preg_match('/^[A-Z0-9-]{1,40}$/', $id) || !backendDownload('GET', 'export?case_id=' . rawurlencode($id))) {
    http_response_code(502);
    exit('Export not made: ' . htmlspecialchars(backendError() ?: 'unknown case'));
}
