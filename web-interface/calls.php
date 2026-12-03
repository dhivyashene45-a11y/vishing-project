<?php
// calls.php - Call Logs with Dynamic Case Links
$page_title = 'Call Logs - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$userEmail = $_GET['user_email'] ?? 'Default Case';
$pending_notifications = $pending_notifications ?? [];

// Dynamically fetch calls via backend helper or built-in case registry
$calls = [];
if (function_exists('getForensicCalls')) {
    $calls = getForensicCalls($userEmail);
} elseif (isset($FORENSIC_CASES)) {
    foreach ($FORENSIC_CASES as $case) {
        $calls[] = [
            'case_id'   => $case['case_id'],
            'report_id' => $case['case_id'],
            'timestamp' => $case['timestamp'],
            'phone'     => $case['phone_number'],
            'duration'  => $case['duration'],
            'risk'      => $case['risk_score'],
            'verdict'   => $case['verdict'],
        ];
    }
} else {
    $calls = [
        ['case_id' => 'F-2026-001', 'report_id' => 'F-2026-001', 'timestamp' => '2026-09-18 18:42:10', 'phone' => '+1 (800) 555-0199', 'duration' => '01:42', 'risk' => 96.4, 'verdict' => 'SPOOF'],
        ['case_id' => 'F-2026-002', 'report_id' => 'F-2026-002', 'timestamp' => '2026-09-18 16:15:00', 'phone' => '+1 (415) 892-1022', 'duration' => '03:10', 'risk' => 2.1,  'verdict' => 'AUTHENTIC'],
    ];
}

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">📞 Intercepted Call History</h2>
                    <p class="text-xs text-slate-400 font-mono">Case: <?= htmlspecialchars($userEmail) ?></p>
                </div>
                <a href="api/export_logs.php?user_email=<?= urlencode($userEmail) ?>"
                   class="px-4 py-2 bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 rounded-xl text-sm font-semibold hover:bg-indigo-600/30 transition flex items-center gap-2">
                    <i class="fa-solid fa-download"></i>Export Logs
                </a>
            </header>

            <div class="p-6 space-y-6">
                <!-- Stats -->
                <div class="grid grid-cols-4 gap-4">
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Total Calls</p>
                        <p class="text-3xl font-bold text-slate-100 font-mono mt-2"><?= count($calls) ?></p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-red-500/30">
                        <p class="text-xs text-red-400 font-mono uppercase">Spoofed</p>
                        <p class="text-3xl font-bold text-red-400 font-mono mt-2">
                            <?= count(array_filter($calls, fn($c) => $c['risk'] > 50)) ?>
                        </p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-emerald-500/30">
                        <p class="text-xs text-emerald-400 font-mono uppercase">Authentic</p>
                        <p class="text-3xl font-bold text-emerald-400 font-mono mt-2">
                            <?= count(array_filter($calls, fn($c) => $c['risk'] <= 50)) ?>
                        </p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-amber-500/30">
                        <p class="text-xs text-amber-400 font-mono uppercase">Avg Risk</p>
                        <p class="text-3xl font-bold text-amber-400 font-mono mt-2">
                            <?= count($calls) > 0 ? round(array_sum(array_column($calls, 'risk')) / count($calls), 1) : 0 ?>%
                        </p>
                    </div>
                </div>

                <!-- Table -->
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800">
                        <h3 class="text-base font-bold text-slate-100 font-sans">Call History Log</h3>
                    </div>
                    <div class="overflow-x-auto">
                        <table class="w-full text-left">
                            <thead class="bg-[#0d111c] border-b border-slate-800">
                                <tr class="text-[11px] uppercase tracking-wider text-slate-400 font-mono">
                                    <th class="py-3 px-6">Case ID</th>
                                    <th class="py-3 px-6">Timestamp</th>
                                    <th class="py-3 px-6">Incoming Number</th>
                                    <th class="py-3 px-6">Duration</th>
                                    <th class="py-3 px-6">Risk</th>
                                    <th class="py-3 px-6">Verdict</th>
                                    <th class="py-3 px-6 text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody class="divide-y divide-slate-800/60">
                                <?php foreach ($calls as $call): 
                                    $targetId = $call['case_id'] ?? $call['report_id'] ?? 'F-2026-001';
                                ?>
                                <tr class="hover:bg-slate-800/30 transition">
                                    <td class="py-4 px-6 font-mono text-xs text-indigo-400 font-semibold">
                                        #<?= htmlspecialchars($targetId) ?>
                                    </td>
                                    <td class="py-4 px-6 text-xs text-slate-400 font-mono"><?= htmlspecialchars($call['timestamp']) ?></td>
                                    <td class="py-4 px-6 font-mono text-sm text-slate-200"><?= htmlspecialchars($call['phone']) ?></td>
                                    <td class="py-4 px-6 font-mono text-xs text-slate-400"><?= htmlspecialchars($call['duration']) ?></td>
                                    <td class="py-4 px-6">
                                        <span class="font-mono text-sm font-bold <?= $call['risk'] > 70 ? 'text-red-400' : ($call['risk'] > 40 ? 'text-amber-400' : 'text-emerald-400') ?>">
                                            <?= $call['risk'] ?>%
                                        </span>
                                    </td>
                                    <td class="py-4 px-6">
                                        <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg border <?= $call['risk'] > 70 ? 'bg-red-500/10 text-red-400 border-red-500/30' : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'; ?>">
                                            <?= htmlspecialchars($call['verdict']) ?>
                                        </span>
                                    </td>
                                    <td class="py-4 px-6 text-right">
                                        <a href="report.php?id=<?= urlencode($targetId) ?>&phone=<?= urlencode($call['phone']) ?>&user_email=<?= urlencode($userEmail) ?>"
                                           class="text-xs font-mono font-semibold text-indigo-400 hover:text-indigo-200 bg-indigo-950/40 border border-indigo-800/50 hover:border-indigo-600 px-3 py-1.5 rounded-lg transition inline-flex items-center gap-1.5">
                                            <i class="fa-solid fa-file-lines text-[10px]"></i>Report
                                        </a>
                                    </td>
                                </tr>
                                <?php endforeach; ?>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>