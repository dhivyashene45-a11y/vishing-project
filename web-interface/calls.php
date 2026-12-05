<?php
$page_title = 'Call Logs - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();
$userEmail = $_GET['user_email'] ?? 'All users';
$calls = getForensicCalls($userEmail, false);
$count = fn($v) => count(array_filter($calls, fn($c) => $c['verdict'] === $v));
include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>
        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10">
                <h2 class="text-xl font-bold text-slate-100">Call Logs</h2>
                <p class="text-xs text-slate-400 font-mono"><?= htmlspecialchars($userEmail) ?></p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-7xl">
                <div class="grid grid-cols-3 gap-4">
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5"><p class="text-xs text-slate-400">Total calls</p><p class="text-3xl font-bold"><?= count($calls) ?></p></div>
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5"><p class="text-xs text-red-400">Flagged as AI voice</p><p class="text-3xl font-bold text-red-400"><?= $count('SPOOF') ?></p></div>
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5"><p class="text-xs text-emerald-400">Checked, human voice</p><p class="text-3xl font-bold text-emerald-400"><?= $count('AUTHENTIC') ?></p></div>
                </div>
                <a class="text-sm text-indigo-400" href="api/export_logs.php?user_email=<?= urlencode($userEmail) ?>">Download as CSV</a>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
                    <table class="w-full text-left text-sm">
                        <tr class="text-xs text-slate-400"><th class="py-2">Case</th><th>User</th><th>Time</th><th>Caller</th><th>Channel</th><th>Risk</th><th>Verdict</th><th></th></tr>
                        <?php foreach ($calls as $c): ?>
                        <tr class="border-t border-slate-800/60 font-mono text-xs">
                            <td class="py-3 text-indigo-400">#<?= htmlspecialchars($c['case_id']) ?></td>
                            <td><?= htmlspecialchars($c['userEmail']) ?></td>
                            <td><?= htmlspecialchars($c['timestamp']) ?></td>
                            <td><?= htmlspecialchars(($c['is_spoofed'] ? $c['phone'] : maskNumber($c['phone'])) . numberBadge($c)) ?></td>
                            <td><?= htmlspecialchars($c['channel'] . ($c['simulated'] ? ' (test)' : '')) ?></td>
                            <td><?= showRisk($c['risk']) ?></td>
                            <td class="<?= verdictClass($c['verdict']) ?>"><?= htmlspecialchars($c['verdict']) ?></td>
                            <td><a class="text-indigo-400" href="forensics.php?id=<?= urlencode($c['doc_id']) ?>">Details</a></td>
                        </tr>
                        <?php endforeach; ?>
                    </table>
                    <?php if (!$calls): ?><p class="text-center text-slate-400 p-4">No calls to show.</p><?php endif; ?>
                </div>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
