<?php
$page_title = 'Settings - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>
        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10">
                <h2 class="text-xl font-bold text-slate-100">Settings</h2>
                <p class="text-xs text-slate-400 font-mono">Current setup (read only)</p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-5xl">
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Signed in as</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($_SESSION['investigator_email'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Backend</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(BACKEND_API_URL)) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Session ends</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(showUnixTime($_SESSION['investigator_token_expires']))) ?></span></div>
                </div>
            </div>
        </main>
    </div>
<script src="live.js"></script>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
