<?php
$page_title = 'Hash Check - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();
$userEmail = $_GET['user_email'] ?? 'All users';
$cases = getForensicCasesMap($userEmail);
$case = getCase($_GET['id'] ?? $_GET['case_id'] ?? array_key_first($cases) ?? '');
$docId = $case['doc_id'] ?? '';
include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>
        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10">
                <h2 class="text-xl font-bold text-slate-100">Hash Check</h2>
                <p class="text-xs text-slate-400 font-mono">Compare a file with the stored SHA-256 hash</p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-5xl">
                <?php if ($cases): ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
                    <label class="text-xs text-slate-400 font-mono uppercase">Case</label>
                    <select onchange="location.href='live_verify.php?id=' + encodeURIComponent(this.value) + '&user_email=' + encodeURIComponent(<?= htmlspecialchars(json_encode($userEmail)) ?>)"
                            class="w-full bg-[#0d111c] border border-slate-700 rounded-xl px-4 py-3 text-slate-200 font-mono text-sm mt-2">
                        <?php foreach ($cases as $id => $c): ?>
                        <option value="<?= htmlspecialchars($id) ?>" <?= $id === $docId ? 'selected' : '' ?>>#<?= htmlspecialchars($c['case_id']) ?> — <?= htmlspecialchars($c['phone']) ?></option>
                        <?php endforeach; ?>
                    </select>
                </div>
                <?php endif; ?>
                <?php if (!$case): ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-center text-slate-400">No case to show. Users must share their logs and you must accept them first.</div>
                <?php else: ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 space-y-4">
                    <p class="text-xs text-slate-400 font-mono uppercase">Stored hash</p>
                    <p class="text-xs font-mono break-all"><?= htmlspecialchars(showHash($case['audio_hash'])) ?></p>
                    <?php if ($case['audio_hash']): ?>
                    <input type="file" accept="audio/*" onchange="checkFile(this.files[0])" class="text-sm">
                    <p id="result" class="text-sm font-mono break-all"></p>
                    <script>
                    async function checkFile(file) {
                        if (!file) return;
                        const out = document.getElementById('result');
                        const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
                        const hex = [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, '0')).join('');
                        const same = hex === <?= json_encode(strtolower((string)$case['audio_hash'])) ?>;
                        out.textContent = (same ? 'MATCH: ' : 'DIFFERENT FILE: ') + hex;
                        out.className = 'text-sm font-mono break-all ' + (same ? 'text-emerald-400' : 'text-red-400');
                    }
                    </script>
                    <?php else: ?>
                    <p class="text-sm text-amber-400">This call has no stored hash, so it cannot be checked.</p>
                    <?php endif; ?>
                </div>
                <?php endif; ?>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
