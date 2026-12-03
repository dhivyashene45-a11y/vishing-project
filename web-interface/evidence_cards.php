<?php
// evidence_cards.php - Evidence Cards with Dynamic Links
$page_title = 'Evidence Cards - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];
$userEmail = $_GET['user_email'] ?? 'Default Case';

// Load real authorized spoofed cases from Firestore (with fallback only if none exist)
$cases_dataset = getForensicCasesMap($userEmail);
if (empty($cases_dataset) && isset($FORENSIC_CASES)) {
    $cases_dataset = $FORENSIC_CASES;
}

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">🔐 Evidence Cards</h2>
                    <p class="text-xs text-slate-400 font-mono">Formal forensic evidence layout per case • <?= htmlspecialchars($userEmail) ?></p>
                </div>
                <span class="px-3 py-1.5 text-xs font-mono font-semibold rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                    <i class="fa-solid fa-lock mr-2"></i><?= count($cases_dataset) ?> Cases
                </span>
            </header>

            <div class="p-6 space-y-5 max-w-5xl">
                <?php if (empty($cases_dataset)): ?>
                    <div class="bg-[#111625] border border-slate-800/80 rounded-2xl p-10 text-center">
                        <i class="fa-solid fa-folder-open text-3xl text-slate-500 mb-3"></i>
                        <h3 class="text-base font-bold text-slate-200">No Authorized Spoofed Cases Found</h3>
                        <p class="text-xs text-slate-400 font-mono mt-1">Accept a user access request in Permissions to load their spoofed call evidence.</p>
                    </div>
                <?php else: ?>
                <?php foreach ($cases_dataset as $case): 
                    $isHighRisk = ($case['risk_label'] ?? 'LOW') === 'HIGH';
                    $isSealed   = !empty($case['sealed']);
                ?>
                <div class="bg-[#111625] border <?= $isHighRisk ? 'border-red-500/40' : 'border-slate-800/80'; ?> rounded-2xl overflow-hidden shadow-2xl">
                    <div class="px-6 py-4 <?= $isHighRisk ? 'bg-red-500/5 border-b border-red-500/30' : 'bg-indigo-500/5 border-b border-slate-800/60'; ?> flex items-center justify-between">
                        <div class="flex items-center gap-4">
                            <div class="px-3 py-1.5 rounded-lg bg-[#0d111c] border border-slate-700">
                                <span class="text-[10px] text-slate-500 font-mono tracking-widest">CASE</span>
                                <p class="text-sm font-bold text-slate-100 font-mono">#<?= htmlspecialchars($case['case_id']) ?></p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg
                                <?= ($case['status'] ?? '') === 'VERIFIED' ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' : 'bg-amber-500/10 text-amber-400 border border-amber-500/30'; ?>">
                                <i class="fa-solid fa-circle text-[6px] mr-1.5"></i><?= htmlspecialchars($case['status'] ?? 'PENDING') ?>
                            </span>
                            <?php if ($isSealed): ?>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/30">
                                <i class="fa-solid fa-lock mr-1"></i>SEALED
                            </span>
                            <?php endif; ?>
                        </div>
                    </div>

                    <div class="p-6">
                        <div class="grid grid-cols-3 gap-4 mb-5">
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Caller</p>
                                <p class="text-sm font-mono text-slate-200 mt-1"><?= htmlspecialchars($case['phone_number']) ?></p>
                            </div>
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Risk</p>
                                <p class="text-sm font-mono font-bold mt-1 <?= ($case['risk_label'] ?? '') === 'HIGH' ? 'text-red-400' : (($case['risk_label'] ?? '') === 'MEDIUM' ? 'text-amber-400' : 'text-emerald-400') ?>">
                                    <?= htmlspecialchars($case['risk_label'] ?? 'N/A') ?>
                                </p>
                            </div>
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Verdict</p>
                                <p class="text-sm font-mono font-bold mt-1 <?= ($case['verdict'] ?? '') === 'SPOOF' ? 'text-red-400' : (($case['verdict'] ?? '') === 'SUSPICIOUS' ? 'text-amber-400' : 'text-emerald-400') ?>">
                                    <?= htmlspecialchars($case['verdict'] ?? 'UNKNOWN') ?>
                                </p>
                            </div>
                        </div>

                        <div class="bg-[#0d111c] border border-slate-800/60 rounded-xl p-4 mb-5">
                            <div class="flex items-center justify-between mb-2">
                                <p class="text-[10px] text-slate-500 font-mono uppercase tracking-wider">
                                    <i class="fa-solid fa-fingerprint text-indigo-400 mr-1"></i>SHA-256 Hash
                                </p>
                                <div class="flex gap-2">
                                    <button onclick="copyHash('<?= htmlspecialchars($case['audio_hash']) ?>')"
                                            class="px-3 py-1 text-[10px] font-mono text-indigo-400 bg-indigo-950/40 border border-indigo-800/50 rounded-md hover:bg-indigo-900/50 transition">
                                        <i class="fa-regular fa-copy mr-1"></i>Copy
                                    </button>
                                    <a href="live_verify.php?id=<?= urlencode($case['case_id']) ?>&user_email=<?= urlencode($userEmail) ?>"
                                       class="px-3 py-1 text-[10px] font-mono text-emerald-400 bg-emerald-950/40 border border-emerald-800/50 rounded-md hover:bg-emerald-900/50 transition">
                                        <i class="fa-solid fa-microscope mr-1"></i>Verify Now
                                    </a>
                                </div>
                            </div>
                            <p class="text-sm font-mono text-emerald-400 break-all"><?= htmlspecialchars($case['audio_hash']) ?></p>
                        </div>

                        <div class="grid grid-cols-3 gap-4 text-xs">
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Recorded</p>
                                <p class="text-slate-300 font-mono mt-0.5"><?= htmlspecialchars($case['timestamp'] ?? 'N/A') ?></p>
                            </div>
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Analysed</p>
                                <p class="text-slate-300 font-mono mt-0.5"><?= htmlspecialchars($case['analysed_at'] ?? 'N/A') ?></p>
                            </div>
                            <div>
                                <p class="text-[10px] text-slate-500 font-mono uppercase">Last Accessed</p>
                                <p class="text-slate-300 font-mono mt-0.5"><?= htmlspecialchars($case['last_accessed_at'] ?? 'N/A') ?></p>
                            </div>
                        </div>
                    </div>

                    <div class="px-6 py-3 bg-[#0d111c] border-t border-slate-800/60 flex items-center justify-between">
                        <div class="flex gap-2">
                            <a href="report.php?id=<?= urlencode($case['case_id']) ?>&phone=<?= urlencode($case['phone_number']) ?>&user_email=<?= urlencode($userEmail) ?>"
                               class="px-3 py-1.5 text-xs font-mono text-indigo-400 bg-indigo-950/40 border border-indigo-800/50 rounded-lg hover:bg-indigo-900/50 transition">
                                <i class="fa-solid fa-file-lines mr-1"></i>Open Report
                            </a>
                            <a href="custody_log.php?id=<?= urlencode($case['case_id']) ?>"
                               class="px-3 py-1.5 text-xs font-mono text-slate-300 bg-slate-800/60 border border-slate-700 rounded-lg hover:bg-slate-700 transition">
                                <i class="fa-solid fa-link mr-1"></i>Chain of Custody
                            </a>
                            <a href="forensics.php?case_id=<?= urlencode($case['case_id']) ?>"
                               class="px-3 py-1.5 text-xs font-mono text-emerald-400 bg-emerald-950/40 border border-emerald-800/50 rounded-lg hover:bg-emerald-900/50 transition">
                                <i class="fa-solid fa-wave-square mr-1"></i>Spectral
                            </a>
                        </div>
                        <span class="text-[10px] text-slate-500 font-mono"><i class="fa-solid fa-gavel mr-1"></i>ACPO Compliant</span>
                    </div>
                </div>
                <?php endforeach; ?>
                <?php endif; ?>
            </div>
        </main>
    </div>

    <script>
        function copyHash(h) { navigator.clipboard.writeText(h).then(() => alert('Copied!')); }
    </script>
<script src="alert_toast.js"></script>
</body>
<?php include 'templates/footer.php'; ?>