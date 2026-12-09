<?php
// templates/footer.php
if (function_exists('pageTiming') && ($_SESSION['investigator_logged_in'] ?? false) === true):
    $t = pageTiming();
?>
<!-- vs-timing <?= json_encode($t) ?> -->
<div title="Page time: PHP, backend, Firestore and Firebase Auth (round trips)"
     style="position:fixed;bottom:18px;right:190px;z-index:60;font:500 10px 'JetBrains Mono',monospace;color:#64748b">
    page <?= $t['page_ms'] ?> ms &middot; PHP <?= $t['php_ms'] ?> &middot; backend <?= $t['backend_ms'] ?>
    (<?= $t['backend_calls'] ?> calls) &middot; Firestore <?= $t['firestore_ms'] ?> (<?= $t['firestore_n'] ?>)
    &middot; Auth <?= $t['auth_ms'] ?> (<?= $t['auth_n'] ?>)
</div>
<?php endif; ?>
</body>
</html>
