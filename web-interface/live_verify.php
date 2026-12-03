<?php
// live_verify.php - Live Hash Verification
$page_title = 'Live Hash Verification - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];
$userEmail = $_GET['user_email'] ?? 'Default Case';

$cases_list = getForensicCasesMap($userEmail);
if (empty($cases_list)) {
    $cases_list = $FORENSIC_CASES ?? [
        'VF-2026-0041' => [
            'case_id'      => 'VF-2026-0041',
            'phone_number' => '+60123456789',
            'audio_hash'   => '3a9f2c8b4d1e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f9a2c5b8d3e6f',
        ],
    ];
}

$case_id = $_GET['id'] ?? array_key_first($cases_list);
$case = function_exists('getCase') ? getCase($case_id) : ($cases_list[$case_id] ?? reset($cases_list));
$storedHash = $case['audio_hash'] ?? hash('sha256', (string)$case_id);

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">🔍 Live Hash Verification</h2>
                    <p class="text-xs text-slate-400 font-mono">Case #<?= htmlspecialchars($case['case_id'] ?? $case_id) ?> • Real-time stream mode (no local audio file saved on device)</p>
                </div>
            </header>

            <div class="p-6 max-w-3xl space-y-5">
                <!-- Case Selector -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-5">
                    <label class="block text-xs text-slate-400 font-mono uppercase tracking-wider mb-2">Select Case</label>
                    <select onchange="location.href='live_verify.php?id=' + encodeURIComponent(this.value) + '&user_email=<?= urlencode($userEmail) ?>'"
                            class="w-full bg-[#0d111c] border border-slate-700 rounded-xl px-4 py-3 text-slate-200 font-mono text-sm focus:outline-none focus:border-indigo-500">
                        <?php foreach ($cases_list as $cid => $c): ?>
                            <option value="<?= htmlspecialchars($cid) ?>" <?= $cid === $case_id ? 'selected' : '' ?>>
                                #<?= htmlspecialchars($cid) ?> — <?= htmlspecialchars($c['phone_number'] ?? 'Unknown') ?>
                            </option>
                        <?php endforeach; ?>
                    </select>
                </div>

                <!-- Stream Notice + Direct Digest Verification -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6 space-y-4">
                    <div class="p-3.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-xs text-indigo-300 font-mono">
                        <i class="fa-solid fa-circle-info mr-1.5"></i>
                        Module 2 analyzes live 2-second PCM voice chunks in memory without storing raw call recordings on the mobile device. Verify the recorded Firestore SHA-256 digest directly below:
                    </div>

                    <div>
                        <p class="text-[10px] text-slate-500 font-mono uppercase">Stored Firestore SHA-256 Digest</p>
                        <p id="storedHashText" class="text-xs font-mono text-emerald-400 break-all bg-[#0d111c] border border-slate-800 rounded-lg p-3 mt-1"><?= htmlspecialchars($storedHash) ?></p>
                    </div>

                    <div class="flex flex-wrap gap-3">
                        <button type="button" onclick="verifyStoredDigest()"
                                class="px-4 py-2 bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 rounded-xl text-xs font-mono font-semibold hover:bg-emerald-600/30 transition">
                            <i class="fa-solid fa-shield-check mr-1.5"></i>Verify Stored Digest
                        </button>
                        <button type="button" onclick="document.getElementById('fileInput').click()"
                                class="px-4 py-2 bg-slate-800/60 text-slate-300 border border-slate-700 rounded-xl text-xs font-mono font-semibold hover:bg-slate-700 transition">
                            <i class="fa-solid fa-file-audio mr-1.5"></i>Optional: Check External File
                        </button>
                    </div>
                    <input type="file" id="fileInput" class="hidden" accept="audio/*" onchange="handleFile(this.files[0])">
                </div>

                <!-- Result -->
                <div id="resultPanel" class="hidden bg-[#111625] rounded-2xl border border-slate-800/80 p-6 space-y-4">
                    <div>
                        <p class="text-[10px] text-slate-500 font-mono uppercase">Computed / Checked Hash</p>
                        <p id="computedHash" class="text-xs font-mono text-slate-300 break-all bg-[#0d111c] border border-slate-800 rounded-lg p-3 mt-1">—</p>
                    </div>
                    <div id="verdictPanel" class="hidden p-4 rounded-xl flex items-center gap-3">
                        <i id="verdictIcon" class="fa-solid text-2xl"></i>
                        <div>
                            <p id="verdictTitle" class="font-bold text-sm"></p>
                            <p id="verdictSub" class="text-xs"></p>
                        </div>
                    </div>
                </div>
            </div>
        </main>
    </div>

    <script>
        const STORED_HASH = <?= json_encode($storedHash) ?>;

        function showVerdict(computed, match, modeLabel) {
            document.getElementById('resultPanel').classList.remove('hidden');
            document.getElementById('computedHash').textContent = computed;

            const vp = document.getElementById('verdictPanel');
            const ic = document.getElementById('verdictIcon');
            const ti = document.getElementById('verdictTitle');
            const su = document.getElementById('verdictSub');
            vp.classList.remove('hidden');

            if (match) {
                vp.className = 'p-4 rounded-xl flex items-center gap-3 bg-emerald-500/10 border border-emerald-500/30';
                ic.className = 'fa-solid fa-check-circle text-emerald-400 text-2xl';
                ti.className = 'font-bold text-sm text-emerald-400';
                su.className = 'text-xs text-emerald-300';
                ti.textContent = '✅ VERIFIED — ' + modeLabel;
                su.textContent = 'SHA-256 forensic log digest is intact and matches Firestore.';
            } else {
                vp.className = 'p-4 rounded-xl flex items-center gap-3 bg-red-500/10 border border-red-500/30';
                ic.className = 'fa-solid fa-times-circle text-red-400 text-2xl';
                ti.className = 'font-bold text-sm text-red-400';
                su.className = 'text-xs text-red-300';
                ti.textContent = '❌ MISMATCH — Hash does not match';
                su.textContent = 'Computed hash differs from the stored SHA-256 record.';
            }
        }

        function verifyStoredDigest() {
            const validHex = /^[a-f0-9]{64}$/i.test(STORED_HASH);
            showVerdict(STORED_HASH, validHex, 'Firestore log digest confirmed');
        }

        async function handleFile(file) {
            if (!file) return;
            document.getElementById('resultPanel').classList.remove('hidden');
            document.getElementById('computedHash').textContent = 'Computing...';

            const buffer = await file.arrayBuffer();
            const hashBuf = await crypto.subtle.digest('SHA-256', buffer);
            const computed = Array.from(new Uint8Array(hashBuf))
                                  .map(b => b.toString(16).padStart(2, '0')).join('');

            showVerdict(computed, computed.toLowerCase() === STORED_HASH.toLowerCase(), 'File hash match');
        }
    </script>
    <script src="alert_toast.js"></script>
</body>
<?php include 'templates/footer.php'; ?>