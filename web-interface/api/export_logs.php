<?php
// api/export_logs.php - Dynamic CSV Log Exporter
require_once '../config.php';
require_once '../data/cases.php';
checkInvestigatorAuth();

$userEmail = $_GET['user_email'] ?? 'System Investigator';

header('Content-Type: text/csv');
header('Content-Disposition: attachment; filename="call_logs_' . date('Y-m-d') . '.csv"');
header('Cache-Control: private, max-age=0, must-revalidate');

$output = fopen('php://output', 'w');

// Header metadata
fputcsv($output, ['Report Target / User:', $userEmail]);
fputcsv($output, ['Export Timestamp:', gmdate('Y-m-d H:i:s') . ' UTC']);
fputcsv($output, []); // Blank line separator

// Column Headers
fputcsv($output, ['Case ID', 'Call ID', 'Phone Number', 'Duration', 'Timestamp', 'Analysed At', 'Verdict', 'Confidence', 'Risk Score', 'Risk Label', 'Status']);

// Write dynamic rows from $FORENSIC_CASES
global $FORENSIC_CASES;
foreach ($FORENSIC_CASES as $case) {
    fputcsv($output, [
        $case['case_id'],
        $case['call_id'],
        $case['phone_number'],
        $case['duration'],
        $case['timestamp'],
        $case['analysed_at'],
        $case['verdict'],
        $case['confidence'] . '%',
        $case['risk_score'] . '%',
        $case['risk_label'],
        $case['status']
    ]);
}

fclose($output);
exit;