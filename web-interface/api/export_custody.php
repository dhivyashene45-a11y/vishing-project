<?php
require_once '../config.php';
checkInvestigatorAuth();
$case = getCase($_GET['id'] ?? '');
if (!$case) {
    http_response_code(404);
    exit('Case not found.');
}
header('Content-Type: application/json');
header('Content-Disposition: attachment; filename="Custody_' . $case['case_id'] . '.json"');
echo json_encode([
    'exported_at' => utcNow(),
    'exported_at_shown' => showUnixTime(time()),
    'exported_by' => $_SESSION['investigator_email'],
    'case'        => $case,
    'custody'     => [],
    'note'        => 'No custody events have been recorded for this case.',
], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES);
