<?php
// web-interface/logout.php - tells the backend (audit trail), then ends the session.
require_once 'config.php';
if (!empty($_SESSION['investigator_id_token'])) {
    backendRequest('POST', 'logout');
}
session_unset();
session_destroy();
header('Location: login.php');
exit;
