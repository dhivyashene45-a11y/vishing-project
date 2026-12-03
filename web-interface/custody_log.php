<?php
// custody_log.php - Chain of Custody (dynamic)
$page_title = 'Chain of Custody - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];
$case_id = $_GET['id'] ?? (isset($FORENSIC_CASES) ? array_key_first($FORENSIC_CASES) : 'F-2026-001');

if (function_exists('getCase')) {
    $data = getCase($case_id);
} else {
    $data = $FORENSIC_CASES[$case_id] ?? [
        'case_id'       => $case_id,
        'status'        => 'VERIFIED',
        'sealed'        => true,
        'custody_chain' => [
            ['action' => 'CREATED',  'timestamp' => '2026-09-18 18:42:10', 'user' => 'System', 'ip' => '127.0.0.1', 'notes' => 'Evidence registered.'],
            ['action' => 'ANALYSED', 'timestamp' => '2026-09-18 18:42:33', 'user' => 'AI Engine', 'ip' => '10.0.4.12', 'notes' => 'Acoustic feature extraction completed.']
        ]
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
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">🔗 Chain of Custody — #<?= htmlspecialchars($data['case_id'] ?? $case_id) ?></h2>
                    <p class="text-xs text-slate-400 font-mono">Immutable evidence access log</p>
                </div>
                <div class="flex items-center gap-3">
                    <a href="report.php?id=<?= urlencode($data['case_id'] ?? $case_id) ?>"
                       class="px-4 py-2 bg-slate-800/60 text-slate-300 border border-slate-700 rounded-xl text-sm font-semibold hover:bg-slate-700 transition">
                        <i class="fa-solid fa-arrow-left mr-1"></i>Back to Report
                    </a>
                    <a href="api/export_custody.php?id=<?= urlencode($data['case_id'] ?? $case_id) ?>"
                       class="px-4 py-2 bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 rounded-xl text-sm font-semibold hover:bg-indigo-600/30 transition">
                        <i class="fa-solid fa-download mr-1"></i>Export Log
                    </a>
                </div>
            </header>

            <div class="p-6 max-w-4xl space-y-6">
                <!-- Summary -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-5">
                    <div class="grid grid-cols-4 gap-4 text-center">
                        <div>
                            <p class="text-xs text-slate-400 font-mono uppercase">Case ID</p>
                            <p class="text-lg font-bold text-indigo-400 font-mono mt-1">#<?= htmlspecialchars($data['case_id'] ?? $case_id) ?></p>
                        </div>
                        <div>
                            <p class="text-xs text-slate-400 font-mono uppercase">Entries</p>
                            <p class="text-lg font-bold text-slate-100 font-mono mt-1"><?= count($data['custody_chain'] ?? []) ?></p>
                        </div>
                        <div>
                            <p class="text-xs text-slate-400 font-mono uppercase">Status</p>
                            <span class="inline-block px-3 py-1 text-xs font-mono font-bold rounded-lg mt-1
                                <?= ($data['status'] ?? 'VERIFIED') === 'VERIFIED' ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' : 'bg-amber-500/10 text-amber-400 border border-amber-500/30'; ?>">
                                <?= htmlspecialchars($data['status'] ?? 'VERIFIED') ?>
                            </span>
                        </div>
                        <div>
                            <p class="text-xs text-slate-400 font-mono uppercase">Sealed</p>
                            <p class="text-lg font-bold mt-1 <?= !empty($data['sealed']) ? 'text-emerald-400' : 'text-slate-500'; ?>">
                                <i class="fa-solid fa-<?= !empty($data['sealed']) ? 'lock' : 'lock-open'; ?>"></i>
                                <?= !empty($data['sealed']) ? 'Yes' : 'No' ?>
                            </p>
                        </div>
                    </div>
                </div>

                <!-- Timeline -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6">
                    <h3 class="text-sm font-bold text-slate-100 mb-6 font-sans">Custody Timeline</h3>

                    <div class="relative pl-8">
                        <?php 
                        $custodyChain = $data['custody_chain'] ?? [];
                        $total = count($custodyChain);
                        foreach ($custodyChain as $index => $entry): 
                            $isLast = $index === $total - 1;
                        ?>
                        <div class="relative pb-8 <?= $isLast ? '' : 'border-l-2 border-indigo-500/30'; ?>">
                            <div class="absolute -left-[25px] top-0 w-4 h-4 rounded-full bg-indigo-500 border-2 border-[#111625]"></div>
                            <div class="bg-[#0d111c] rounded-lg p-4 border border-slate-800/60 hover:border-indigo-500/30 transition">
                                <div class="flex items-start justify-between mb-2">
                                    <div>
                                        <p class="text-sm font-bold text-slate-100 font-sans"><?= htmlspecialchars($entry['action']) ?></p>
                                        <p class="text-xs text-slate-400 font-mono mt-0.5"><?= htmlspecialchars($entry['timestamp']) ?></p>
                                    </div>
                                    <span class="px-2 py-0.5 text-[10px] font-mono rounded bg-slate-800/60 text-slate-400">#<?= $index + 1; ?></span>
                                </div>
                                <div class="flex flex-wrap gap-4 text-xs mt-3">
                                    <div class="flex items-center gap-1.5 text-slate-400">
                                        <i class="fa-regular fa-user text-indigo-400"></i>
                                        <span><?= htmlspecialchars($entry['user']) ?></span>
                                    </div>
                                    <div class="flex items-center gap-1.5 text-slate-400">
                                        <i class="fa-solid fa-network-wired text-indigo-400"></i>
                                        <span class="font-mono"><?= htmlspecialchars($entry['ip'] ?? '127.0.0.1') ?></span>
                                    </div>
                                </div>
                                <?php if (!empty($entry['notes'])): ?>
                                <p class="text-xs text-slate-400 mt-2 italic">"<?= htmlspecialchars($entry['notes']) ?>"</p>
                                <?php endif; ?>
                            </div>
                        </div>
                        <?php endforeach; ?>
                    </div>
                </div>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
</body>
<?php include 'templates/footer.php'; ?>