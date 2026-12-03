<?php
// This page moved to the dashboard.
header('Location: index.php?user_email=' . urlencode($_GET['user_email'] ?? ''));
exit;
