<?php
// forensics.php - Spectral Voice Forensic Diagnostic (dynamic)
$page_title = 'Spectral Diagnostics - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];
$userEmail = $_GET['user_email'] ?? 'Default Case';

// Load real authorized spoofed cases from Firestore
$cases_list = getForensicCasesMap($userEmail);
if (empty($cases_list)) {
    $cases_list = $FORENSIC_CASES ?? [
        'F-2026-001' => [
            'case_id'      => 'F-2026-001',
            'phone_number' => '+1 (800) 555-0199',
            'verdict'      => 'SPOOF',
            'confidence'   => 96.4,
            'risk_score'   => 96,
            'audio_hash'   => '3f8c4e2a1b6d9e7f5c3a8b2d4e6f9a1c3d5e7f9b2d4e6f8a1c3d5e7f9b2d4e6f',
        ],
    ];
}

$case_id = $_GET['case_id'] ?? $_GET['id'] ?? array_key_first($cases_list);
$case = getCase($case_id) ?? ($cases_list[$case_id] ?? reset($cases_list));

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">🎙️ Spectral Voice Forensic Diagnostic</h2>
                    <p class="text-xs text-slate-400 font-mono">Case #<?= htmlspecialchars($case['case_id']) ?> • <?= htmlspecialchars($case['phone_number']) ?></p>
                </div>
                <div class="flex items-center gap-3">
                    <span class="px-3 py-1.5 text-xs font-mono font-semibold rounded-full 
                        <?= $case['verdict'] === 'SPOOF' ? 'bg-red-500/20 text-red-400 border border-red-500/30' : 
                            ($case['verdict'] === 'SUSPICIOUS' ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30' : 
                            'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'); ?>">
                        <i class="fa-solid fa-robot mr-2"></i><?= htmlspecialchars($case['verdict']) ?>
                    </span>
                    <a href="report.php?id=<?= urlencode($case['case_id']) ?>&phone=<?= urlencode($case['phone_number']) ?>&user_email=<?= urlencode($userEmail) ?>"
                       class="px-4 py-2 bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 rounded-xl text-sm font-semibold hover:bg-indigo-600/30 transition flex items-center gap-2">
                        <i class="fa-solid fa-file-lines"></i>Full Report
                    </a>
                </div>
            </header>

            <div class="p-6 space-y-6 max-w-7xl">

                <!-- Case Selector -->
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-4">
                    <label class="text-xs text-slate-400 font-mono uppercase tracking-wider">Switch Case</label>
                    <select onchange="location.href='forensics.php?case_id=' + encodeURIComponent(this.value) + '&user_email=<?= urlencode($userEmail) ?>'"
                            class="w-full bg-[#0d111c] border border-slate-700 rounded-xl px-4 py-3 text-slate-200 font-mono text-sm focus:outline-none focus:border-indigo-500 mt-2">
                        <?php foreach ($cases_list as $cid => $c): ?>
                            <option value="<?= htmlspecialchars($cid) ?>" <?= $cid === $case_id ? 'selected' : '' ?>>
                                #<?= htmlspecialchars($cid) ?> — <?= htmlspecialchars($c['phone_number']) ?> (<?= htmlspecialchars($c['verdict']) ?>)
                            </option>
                        <?php endforeach; ?>
                    </select>
                </div>

                <!-- Info Banner -->
                <div class="bg-[#111625] rounded-xl border border-indigo-500/30 p-5 flex items-center gap-3">
                    <i class="fa-solid fa-circle-info text-indigo-400 text-lg"></i>
                    <p class="text-sm text-slate-300">
                        Acoustic analysis for case <strong class="text-indigo-400">#<?= htmlspecialchars($case['case_id']) ?></strong> — caller <?= htmlspecialchars($case['phone_number']) ?>.
                    </p>
                </div>

                <!-- Summary -->
                <div class="grid grid-cols-4 gap-4">
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Verdict</p>
                        <p class="mt-2 text-lg font-bold font-sans <?= $case['verdict'] === 'SPOOF' ? 'text-red-400' : 'text-emerald-400'; ?>"><?= htmlspecialchars($case['verdict']) ?></p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Confidence</p>
                        <p class="mt-2 text-2xl font-bold text-slate-100 font-mono"><?= $case['confidence'] ?>%</p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Risk Score</p>
                        <p class="mt-2 text-2xl font-bold <?= $case['risk_score'] > 70 ? 'text-red-400' : 'text-emerald-400'; ?> font-mono"><?= $case['risk_score'] ?>%</p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Caller</p>
                        <p class="mt-2 text-sm font-mono text-slate-200"><?= htmlspecialchars($case['phone_number']) ?></p>
                    </div>
                </div>

                <!-- Diagnostics -->
                <div class="grid grid-cols-2 gap-6">
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
                        <h3 class="text-sm font-bold text-emerald-400 mb-4 font-sans flex items-center gap-2">
                            <i class="fa-solid fa-wave-square"></i>MFCC Feature Distance Analysis
                        </h3>
                        <div class="space-y-4">
                            <div>
                                <div class="flex justify-between mb-2">
                                    <span class="text-xs text-slate-400">F0 Variation</span>
                                    <span class="text-xs font-mono text-emerald-400 font-bold">84.2 Hz</span>
                                </div>
                                <div class="h-2 bg-slate-800 rounded-full overflow-hidden">
                                    <div class="h-full bg-emerald-500 rounded-full" style="width: 82%"></div>
                                </div>
                            </div>
                            <div>
                                <div class="flex justify-between mb-2">
                                    <span class="text-xs text-slate-400">Jitter</span>
                                    <span class="text-xs font-mono text-indigo-400 font-bold">0.41%</span>
                                </div>
                                <div class="h-2 bg-slate-800 rounded-full overflow-hidden">
                                    <div class="h-full bg-indigo-500 rounded-full" style="width: 35%"></div>
                                </div>
                            </div>
                        </div>
                    </div>

                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
                        <h3 class="text-sm font-bold text-red-400 mb-4 font-sans flex items-center gap-2">
                            <i class="fa-solid fa-triangle-exclamation"></i>Synthetic Voice Signatures
                        </h3>
                        <div class="space-y-4">
                            <div>
                                <div class="flex justify-between mb-2">
                                    <span class="text-xs text-slate-400">Phase Distortion</span>
                                    <span class="text-xs font-mono text-red-400 font-bold">7.82 / 10</span>
                                </div>
                                <div class="h-2 bg-slate-800 rounded-full overflow-hidden">
                                    <div class="h-full bg-red-500 rounded-full" style="width: 78%"></div>
                                </div>
                            </div>
                            <div>
                                <div class="flex justify-between mb-2">
                                    <span class="text-xs text-slate-400">Vocoder Artifact</span>
                                    <span class="text-xs font-mono text-amber-400 font-bold">94.1%</span>
                                </div>
                                <div class="h-2 bg-slate-800 rounded-full overflow-hidden">
                                    <div class="h-full bg-amber-500 rounded-full" style="width: 94%"></div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- SHA-256 Preview -->
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
                    <h3 class="text-sm font-bold text-slate-100 mb-3 font-sans flex items-center gap-2">
                        <i class="fa-solid fa-fingerprint text-indigo-400"></i>SHA-256 Hash
                    </h3>
                    <div class="bg-[#0d111c] rounded-lg p-3 border border-slate-700/50">
                        <p class="text-sm font-mono text-emerald-400 break-all"><?= htmlspecialchars($case['audio_hash']) ?></p>
                    </div>
                </div>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
</body>
<?php include 'templates/footer.php'; ?>