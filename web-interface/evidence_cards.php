<?php
$page_title = 'Evidence Cards - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();
$cases = getForensicCasesMap($_GET['user_email'] ?? 'All users');
include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>
        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10">
                <h2 class="text-xl font-bold text-slate-100">Evidence Cards</h2>
                <p class="text-xs text-slate-400 font-mono">Flagged calls of users who share with you</p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-5xl">
                <?php if (!$cases): ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-center text-slate-400">No flagged calls to show.</div>
                <?php endif; ?>
                <?php foreach ($cases as $id => $case): $q = urlencode($id); ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Case</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['case_id'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">User</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['userEmail'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Caller</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars($case['phone'] . numberBadge($case)) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Time</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['timestamp'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Channel</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars($case['channel'] . ($case['simulated'] ? ' (simulated test call)' : '')) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Verdict</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['verdict'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Peak AI-voice risk</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(showRisk($case['risk']))) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Checks made</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['analyses'] ?? '—')) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Model</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['model_version'] ?? '—')) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Calibration</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['calibration_profile'] ?? '—')) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Reason</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['reason'] ?: '—')) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">SHA-256</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(showHash($case['audio_hash']))) ?></span></div>
                    <div class="flex gap-4 pt-3 text-indigo-400 text-xs font-mono">
                        <a href="forensics.php?id=<?= $q ?>">Analysis</a>
                        <a href="custody_log.php?id=<?= $q ?>">Custody</a>
                        <a href="live_verify.php?id=<?= $q ?>">Hash check</a>
                        <a href="api/export_pdf.php?id=<?= $q ?>">PDF</a>
                    </div>
                </div>
                <?php endforeach; ?>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
