<?php
// Call logs as a ZIP: calls.csv, calls.json + manifest.json with the SHA-256 of each file.
require_once '../config.php';
checkInvestigatorAuth();
$email = trim((string)($_GET['user_email'] ?? ''));
$query = $email !== '' && $email !== 'All users' ? '?email=' . rawurlencode($email) : '';
if (!backendDownload('GET', 'export' . $query)) {
    http_response_code(502);
    exit('Export not made: ' . htmlspecialchars(backendError()));
}
