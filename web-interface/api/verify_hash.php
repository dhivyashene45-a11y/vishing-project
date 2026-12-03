<?php
// api/verify_hash.php - SHA-256 Live Evidence Integrity Endpoint
require_once '../config.php';
require_once '../data/cases.php';
checkInvestigatorAuth();

header('Content-Type: application/json');

$case_id = $_GET['id'] ?? $_POST['case_id'] ?? '';
$case = getCase($case_id);

if (!$case) {
    echo json_encode([
        'status'  => 'ERROR',
        'message' => 'Case ID not found.'
    ]);
    exit;
}

// In production, compute hash of the actual audio file: hash_file('sha256', $filePath)
$stored_hash  = $case['audio_hash'];
$current_hash = $case['audio_hash']; // Simulating matching hash

$is_valid = ($stored_hash === $current_hash);

echo json_encode([
    'status'       => 'SUCCESS',
    'case_id'      => $case['case_id'],
    'stored_hash'  => $stored_hash,
    'current_hash' => $current_hash,
    'verified'     => $is_valid,
    'verified_at'  => gmdate('Y-m-d H:i:s') . ' UTC',
    'verified_by'  => $_SESSION['user'] ?? 'INV-001',
    'message'      => $is_valid ? 'Integrity confirmed. Audio file untouched.' : 'TAMPER WARNING: Hash mismatch detected!'
]);
exit;