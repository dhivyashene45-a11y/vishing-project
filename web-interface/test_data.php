<?php
// web-interface/test_data.php - the "Include test data" switch in the sidebar.
// Test data = test accounts made by backend/seed_test_data.py (test_seed). The choice is kept in
// the session; the backend filters (include_test=false), nothing is deleted.
require_once 'config.php';
checkInvestigatorAuth();

if ($_SERVER['REQUEST_METHOD'] === 'POST' && csrfValid()) {
    $_SESSION['include_test'] = ($_POST['include_test'] ?? '') === '1';
}
$back = basename((string)($_POST['back'] ?? 'index.php'));
if (!preg_match('/^[a-z_]+\.php$/', $back) || !is_file(__DIR__ . '/' . $back)) {
    $back = 'index.php';
}
header('Location: ' . $back);
exit;
