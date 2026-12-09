<?php
// templates/sidebar.php
$current_page = basename($_SERVER['PHP_SELF']);

// Check both $pending_notifications and $pendingRequests for compatibility
if (isset($pending_notifications) && is_array($pending_notifications)) {
    $pending_count = count($pending_notifications);
} elseif (isset($pendingRequests) && is_array($pendingRequests)) {
    $pending_count = count($pendingRequests);
} else {
    $pending_count = 0;
}
?>
<aside class="w-64 bg-[#0d111c] h-screen border-r border-slate-800/80 flex flex-col fixed top-0 left-0 z-50">
    <!-- Brand -->
    <div class="p-6 border-b border-slate-800/60">
        <div class="flex items-center gap-3">
            <div class="h-10 w-10 rounded-xl bg-gradient-to-tr from-indigo-600 to-indigo-400 flex items-center justify-center shadow-[0_0_20px_rgba(99,102,241,0.3)]">
                <i class="fa-solid fa-shield-halved text-white text-lg"></i>
            </div>
            <div>
                <h1 class="font-bold text-base text-slate-100 font-sans">Vishing Shield</h1>
                <p class="text-[10px] text-indigo-400 font-mono tracking-wider">INVESTIGATOR</p>
            </div>
        </div>
    </div>

    <!-- Navigation -->
    <nav class="flex-1 p-4 space-y-1 overflow-y-auto">

        <!-- Dashboard -->
        <a href="index.php"
           class="flex items-center justify-between px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'index.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <div class="flex items-center gap-3">
                <i class="fa-solid fa-chart-pie w-5 text-center"></i>
                <span>Dashboard</span>
            </div>
        </a>

        <!-- Access Requests / Permissions (ADDED LINK HERE) -->
        <a href="permissions.php"
           class="flex items-center justify-between px-4 py-3 rounded-xl text-sm font-medium transition <?= ($current_page == 'permissions.php' || $current_page == 'access_requests.php') ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <div class="flex items-center gap-3">
                <i class="fa-solid fa-user-shield w-5 text-center"></i>
                <span>Permissions</span>
            </div>
            <?php if ($pending_count > 0): ?>
            <span class="px-2 py-0.5 text-[10px] font-mono font-semibold rounded-full bg-amber-500/20 text-amber-400 border border-amber-500/30 animate-pulse"><?= $pending_count ?></span>
            <?php endif; ?>
        </a>

        <!-- Call Logs -->
        <a href="calls.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'calls.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-phone-volume w-5 text-center"></i>
            <span>Call Logs</span>
        </a>

        <!-- Call Analysis -->
        <a href="forensics.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'forensics.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-wave-square w-5 text-center"></i>
            <span>Call Analysis</span>
        </a>

        <!-- Cases, custody, audit -->
        <a href="cases.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= ($current_page == 'cases.php' || $current_page == 'case.php') ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-folder-open w-5 text-center"></i>
            <span>Cases</span>
        </a>
        <a href="custody_log.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= ($current_page == 'custody_log.php') ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-link w-5 text-center"></i>
            <span>Chain of Custody</span>
        </a>
        <a href="blocklist.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= ($current_page == 'blocklist.php') ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-ban w-5 text-center"></i>
            <span>Blocklist</span>
        </a>
        <a href="audit.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= ($current_page == 'audit.php') ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-clipboard-list w-5 text-center"></i>
            <span>Audit Trail</span>
        </a>
        <!-- Forensic Report -->
        <a href="report.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'report.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-file-lines w-5 text-center"></i>
            <span>User Summary</span>
        </a>

        <!-- Model Status -->
        <a href="model_status.php"
           class="flex items-center justify-between px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'model_status.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <div class="flex items-center gap-3">
                <i class="fa-solid fa-microchip w-5 text-center"></i>
                <span>Model Status</span>
            </div>
        </a>

        <!-- Settings -->
        <a href="settings.php"
           class="flex items-center gap-3 px-4 py-3 rounded-xl text-sm font-medium transition <?= $current_page == 'settings.php' ? 'bg-indigo-600/20 text-indigo-400 border border-indigo-500/30' : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'; ?>">
            <i class="fa-solid fa-sliders w-5 text-center"></i>
            <span>Settings</span>
        </a>

    </nav>

    <!-- Refresh: reloads this page with fresh data (the backend otherwise reuses its list for 30 s) -->
    <?php $refresh_query = http_build_query(array_merge(array_diff_key($_GET, ['refresh' => 1]), ['refresh' => 1])); ?>
    <div class="px-4 pt-3 border-t border-slate-800/60">
        <a id="refresh-data" href="<?= htmlspecialchars($current_page . '?' . $refresh_query) ?>"
           class="w-full flex items-center justify-between text-xs text-slate-400 hover:text-slate-200 transition"
           title="Data is refreshed automatically once a minute while the page is open">
            <span>Refresh data</span>
            <i class="fa-solid fa-rotate-right"></i>
        </a>
    </div>

    <!-- Include test data (test accounts from backend/seed_test_data.py) -->
    <form method="POST" action="test_data.php" class="px-4 py-3 border-t border-slate-800/60">
        <?= csrfField() ?>
        <input type="hidden" name="back" value="<?= htmlspecialchars($current_page) ?>">
        <input type="hidden" name="include_test" value="<?= includeTestData() ? '0' : '1' ?>">
        <button type="submit" class="w-full flex items-center justify-between text-xs text-slate-400 hover:text-slate-200 transition"
                title="Test accounts (testuserNN@vs-test.invalid) created for checking the dashboard">
            <span>Include test data</span>
            <span class="relative inline-block h-4 w-8 rounded-full transition <?= includeTestData() ? 'bg-indigo-600' : 'bg-slate-700' ?>">
                <span class="absolute top-0.5 h-3 w-3 rounded-full bg-white transition <?= includeTestData() ? 'left-4' : 'left-0.5' ?>"></span>
            </span>
        </button>
    </form>

    <!-- Profile -->
    <div class="p-4 border-t border-slate-800/60 bg-[#090c14]">
        <div class="flex items-center gap-3 p-2 rounded-xl bg-slate-900/80 border border-slate-800">
            <div class="h-8 w-8 rounded-full bg-indigo-950/80 flex items-center justify-center">
                <i class="fa-solid fa-user-shield text-indigo-400 text-sm"></i>
            </div>
            <div class="truncate flex-1 min-w-0">
                <p class="text-xs font-semibold text-slate-200 truncate font-sans">Investigator</p>
                <p class="text-[10px] text-slate-500 font-mono truncate"><?= htmlspecialchars($_SESSION['investigator_email'] ?? '') ?></p>
            </div>
            <a href="logout.php" class="text-slate-500 hover:text-red-400 transition" title="Logout">
                <i class="fa-solid fa-right-from-bracket text-xs"></i>
            </a>
        </div>
    </div>
</aside>