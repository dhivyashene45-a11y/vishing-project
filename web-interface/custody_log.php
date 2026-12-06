<?php
// custody_log.php - the append-only chain of custody of one case (VoIP and SIM evidence alike).
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$cases = backendRequest('GET', 'cases') ?? [];
$id = strtoupper(trim((string)($_GET['id'] ?? ($cases[0]['case_id'] ?? ''))));
$d = $id !== '' ? backendRequest('GET', 'cases/' . rawurlencode($id)) : null;

pageStart('Chain of Custody', 'Who did what to the evidence, when (MYT with UTC) and with which hash. Entries cannot be changed or deleted.',
    $d ? linkButton('api/export_custody.php?id=' . urlencode($id), 'Export (ZIP + manifest)', 'fa-file-zipper') : '');
?>
<form method="GET" class="bg-[#111625] rounded-xl border border-slate-800/80 p-4 flex gap-3 items-end">
    <label class="text-xs text-slate-400">Case
        <select name="id" onchange="this.form.submit()" class="bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 block mt-1 w-96">
            <?php foreach ($cases as $c): ?>
            <option value="<?= e($c['case_id']) ?>" <?= $c['case_id'] === $id ? 'selected' : '' ?>><?= e($c['case_id'] . ' — ' . $c['title'] . ' (' . $c['status'] . ')') ?></option>
            <?php endforeach; ?>
        </select></label>
    <?= $d ? linkButton('case.php?id=' . urlencode($id), 'Open case') : '' ?>
</form>
<?php if (!$cases): ?>
    <?= card('<p class="text-slate-400 text-sm">No cases yet. Open one from a call on Call Analysis.</p>') ?>
<?php elseif ($d): $custody = $d['custody']; ?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <p class="mb-3 text-sm">Hash chain: <?= badge($custody['chain']['ok'] ? 'intact' : 'broken at entry ' . $custody['chain']['broken_at']) ?>
        <span class="text-xs text-slate-500">Each entry hash = SHA-256(previous entry hash + this entry). Changing or removing any entry breaks every later hash.</span></p>
    <?php include 'templates/custody_table.php'; ?>
</section>
<?php endif; ?>
<?php pageEnd();
