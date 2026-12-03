<?php
// api/accept_case.php
require_once '../config.php';
require_once '../data/cases.php';
checkInvestigatorAuth();

$case_id = $_GET['id'] ?? $_POST['case_id'] ?? null;

if ($case_id && isset($FORENSIC_CASES[$case_id])) {
    // Update status in session/datastore
    $_SESSION['accepted_cases'][$case_id] = true;
    
    // Log the acceptance in custody chain
    $FORENSIC_CASES[$case_id]['status'] = 'ACCEPTED';
    $FORENSIC_CASES[$case_id]['custody_chain'][] = [
        'action'    => 'ACCEPTED',
        'timestamp' => gmdate('Y-m-d H:i:s'),
        'user'      => $_SESSION['user'] ?? 'INV-001',
        'ip'        => $_SERVER['REMOTE_ADDR'] ?? '127.0.0.1',
        'notes'     => 'Case request accepted by investigator.'
    ];
}

// Redirect to the Accepted Cases page
header('Location: ../accepted_cases.php?accepted_id=' . urlencode($case_id));
exit;