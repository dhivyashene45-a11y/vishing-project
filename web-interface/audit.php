<?php
// audit.php - investigator audit trail: logins, views, decisions, exports (append-only hash chain).
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$a = backendRequest('GET', 'audit');
$action = $_GET['action'] ?? '';
$entries = $a ? array_values(array_filter($a['entries'], fn($x) => $action === '' || $x['action'] === $action)) : [];
$actions = $a ? array_unique(array_column($a['entries'], 'action')) : [];
sort($actions);

pageStart('Audit Trail', 'Every investigator login, view, decision and export. Newest first. Times in MYT with UTC.');
if ($a): ?>
<form method="GET" class="bg-[#111625] rounded-xl border border-slate-800/80 p-4 flex gap-3 items-end">
    <label class="text-xs text-slate-400">Action
        <select name="action" onchange="this.form.submit()" class="bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 block mt-1">
            <option value="">All</option>
            <?php foreach ($actions as $x): ?><option <?= $x === $action ? 'selected' : '' ?>><?= e($x) ?></option><?php endforeach; ?>
        </select></label>
    <p class="text-sm">Hash chain: <?= badge($a['chain']['ok'] ? 'intact' : 'broken at entry ' . $a['chain']['broken_at']) ?>
        <span class="text-xs text-slate-500"><?= (int)$a['chain']['entries'] ?> entries</span></p>
</form>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
    <?= tableStart([['#', 3], ['Time (MYT / UTC)', 11.5], ['Investigator', 10.5], ['Action', 8.5], ['Target', 10],
        ['Detail', 11], ['Entry hash', 8.5]], 'text-xs font-mono') ?>
        <?php foreach ($entries as $x): ?>
        <tr>
            <td><?= (int)$x['seq'] ?></td>
            <td><?= e(showTimeBoth($x['at'])) ?></td>
            <td><?= e($x['investigator']) ?></td>
            <td><?= badge($x['action']) ?></td>
            <td><?= e($x['target']) ?></td>
            <td class="text-slate-400"><?= e($x['detail']) ?></td>
            <td class="text-slate-500 vs-nowrap"><?= e(substr($x['entry_hash'], 0, 16)) ?>…</td>
        </tr>
        <?php endforeach; ?>
    <?= tableEnd() ?>
</section>
<?php endif;
pageEnd();
