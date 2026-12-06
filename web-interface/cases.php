<?php
// cases.php - all cases. A case is opened from a call (Call Analysis -> Open new case).
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$cases = backendRequest('GET', 'cases') ?? [];
$status = $_GET['status'] ?? '';
$search = trim($_GET['q'] ?? '');
$shown = array_values(array_filter($cases, fn($c) =>
    ($status === '' || $c['status'] === $status)
    && ($search === '' || stripos($c['case_id'] . ' ' . $c['title'] . ' ' . $c['user_email'], $search) !== false)));
$input = 'bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200';

pageStart('Cases', 'Case ID, investigator, status and evidence. Open a case from a call on Call Analysis.',
    linkButton('calls.php', 'Find a call', 'fa-magnifying-glass'));
?>
<form method="GET" class="flex flex-wrap gap-3 items-end bg-[#111625] rounded-xl border border-slate-800/80 p-4">
    <label class="text-xs text-slate-400">Search<input name="q" value="<?= e($search) ?>" placeholder="Case ID, title or user" class="<?= $input ?> w-72 block mt-1"></label>
    <label class="text-xs text-slate-400">Status
        <select name="status" class="<?= $input ?> block mt-1"><option value="">Any</option>
            <?php foreach (['open', 'under review', 'closed'] as $s): ?><option <?= $s === $status ? 'selected' : '' ?>><?= $s ?></option><?php endforeach; ?>
        </select></label>
    <?= button('Filter', 'fa-filter') ?>
</form>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <table class="w-full text-left text-sm">
        <tr class="text-xs text-slate-400"><th class="py-2">Case ID</th><th>Title</th><th>User</th><th>Investigator</th><th>Opened (MYT / UTC)</th><th>Evidence</th><th>Status</th><th>Consent</th></tr>
        <?php foreach ($shown as $c): ?>
        <tr class="border-t border-slate-800/60 text-xs">
            <td class="py-3 font-mono"><a class="text-indigo-400 hover:underline" href="case.php?id=<?= urlencode($c['case_id']) ?>"><?= e($c['case_id']) ?></a></td>
            <td><?= e($c['title']) ?></td>
            <td class="font-mono"><?= e($c['user_email']) ?></td>
            <td class="font-mono"><?= e($c['investigator']) ?></td>
            <td class="font-mono"><?= e(showTimeBoth($c['created_at'])) ?></td>
            <td><?= (int)$c['evidence_count'] ?></td>
            <td><?= badge($c['status']) ?></td>
            <td><?= badge($c['consent'] ? 'granted' : 'withdrawn') ?></td>
        </tr>
        <?php endforeach; ?>
    </table>
    <?php if (!$shown): ?><p class="text-center text-slate-400 p-4">No cases yet.</p><?php endif; ?>
</section>
<?php pageEnd();
