<?php
$page_title = 'Chain of Custody - Vishing Shield';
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
                <h2 class="text-xl font-bold text-slate-100">Chain of Custody</h2>
                <p class="text-xs text-slate-400 font-mono">Recorded evidence events</p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-5xl">
                <?php if ($cases): ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
                    <label class="text-xs text-slate-400 font-mono uppercase">Case</label>
                    <select onchange="location.href='custody_log.php?id=' + encodeURIComponent(this.value) + '&user_email=' + encodeURIComponent(<?= htmlspecialchars(json_encode($userEmail)) ?>)"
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
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Case</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($case['case_id'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">SHA-256</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(showHash($case['audio_hash']))) ?></span></div>
                </div>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-center text-slate-400">No custody events have been recorded for this case.</div>
                <?php endif; ?>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
