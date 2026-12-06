<?php
// The forensic report of one case, made by the backend with ReportLab. Recorded in custody and audit.
require_once '../config.php';
checkInvestigatorAuth();
$id = strtoupper(trim((string)($_GET['id'] ?? '')));
if (!preg_match('/^[A-Z0-9-]{1,40}$/', $id) || !backendDownload('GET', 'cases/' . rawurlencode($id) . '/report.pdf')) {
    http_response_code(502);
    exit('Report not made: ' . htmlspecialchars(backendError() ?: 'unknown case'));
}
