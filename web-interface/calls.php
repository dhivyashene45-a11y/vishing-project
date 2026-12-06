<?php
// calls.php - call logs of users who share with you, with search and filters.
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$f = [
    'user_email' => trim($_GET['user_email'] ?? ''),
    'number'     => trim($_GET['number'] ?? ''),
    'verdict'    => $_GET['verdict'] ?? '',
    'min_risk'   => $_GET['min_risk'] ?? '',
    'from'       => $_GET['from'] ?? '',
    'to'         => $_GET['to'] ?? '',
    'case'       => strtoupper(trim($_GET['case'] ?? '')),
];
$all = getForensicCalls($f['user_email'] ?: 'All users', false);

// case filter: calls that are evidence in that case
$caseCalls = null;
if ($f['case'] !== '') {
    $c = backendRequest('GET', 'cases/' . rawurlencode($f['case']));
    $caseCalls = $c ? array_column($c['evidence'], 'call_log_id') : [];
}
$myt = new DateTimeZone(DISPLAY_ZONE);
$calls = array_values(array_filter($all, function ($c) use ($f, $caseCalls, $myt) {
    if ($f['number'] !== '' && stripos(preg_replace('/\D/', '', $c['phone']), preg_replace('/\D/', '', $f['number'])) === false) return false;
    if ($f['verdict'] !== '' && strcasecmp(verdictText($c), $f['verdict']) !== 0 && strcasecmp($c['verdict'], $f['verdict']) !== 0) return false;
    if ($f['min_risk'] !== '' && ($c['risk'] === null || $c['risk'] < (float)$f['min_risk'])) return false;
    if ($caseCalls !== null && !in_array($c['doc_id'], $caseCalls, true)) return false;
    if ($f['from'] !== '' || $f['to'] !== '') {
        if (empty($c['timestamp_utc'])) return false;
        $day = (new DateTimeImmutable($c['timestamp_utc']))->setTimezone($myt)->format('Y-m-d');   // dates are MYT days
        if ($f['from'] !== '' && $day < $f['from']) return false;
        if ($f['to'] !== '' && $day > $f['to']) return false;
    }
    return true;
}));
$users = array_unique(array_column($all, 'userEmail'));
$verdicts = ['AI likely', 'Human likely', 'Uncertain', 'SPOOF', 'AUTHENTIC', 'NO SPEECH', 'NOT ANALYSED', 'BLOCKED'];
$input = 'bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200';

pageStart('Call Logs', 'Users who share with you and whom you accepted. Times in MYT, UTC in brackets.',
    linkButton('api/export_logs.php?user_email=' . urlencode($f['user_email']), 'Export CSV + JSON (with hash manifest)', 'fa-file-zipper'));
?>
<form method="GET" class="bg-[#111625] rounded-xl border border-slate-800/80 p-4 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-8 gap-3 items-end">
    <label class="text-xs text-slate-400 col-span-2">User
        <select name="user_email" class="<?= $input ?> w-full mt-1">
            <option value="">All users</option>
            <?php foreach ($users as $u): ?><option <?= $u === $f['user_email'] ? 'selected' : '' ?>><?= e($u) ?></option><?php endforeach; ?>
        </select></label>
    <label class="text-xs text-slate-400">Number<input name="number" value="<?= e($f['number']) ?>" placeholder="e.g. 0123" class="<?= $input ?> w-full mt-1"></label>
    <label class="text-xs text-slate-400">Verdict
        <select name="verdict" class="<?= $input ?> w-full mt-1"><option value="">Any</option>
            <?php foreach ($verdicts as $v): ?><option <?= $v === $f['verdict'] ? 'selected' : '' ?>><?= e($v) ?></option><?php endforeach; ?>
        </select></label>
    <label class="text-xs text-slate-400">Risk at least %<input name="min_risk" type="number" min="0" max="100" value="<?= e($f['min_risk']) ?>" class="<?= $input ?> w-full mt-1"></label>
    <label class="text-xs text-slate-400">From (MYT)<input name="from" type="date" value="<?= e($f['from']) ?>" class="<?= $input ?> w-full mt-1"></label>
    <label class="text-xs text-slate-400">To (MYT)<input name="to" type="date" value="<?= e($f['to']) ?>" class="<?= $input ?> w-full mt-1"></label>
    <label class="text-xs text-slate-400">Case ID<input name="case" value="<?= e($f['case']) ?>" placeholder="VS-2026-0001" class="<?= $input ?> w-full mt-1"></label>
    <div class="flex gap-2 col-span-2 md:col-span-4 xl:col-span-8">
        <?= button('Search', 'fa-magnifying-glass') ?>
        <?= linkButton('calls.php', 'Clear') ?>
    </div>
</form>

<div class="grid grid-cols-3 gap-4">
    <?= card('<p class="text-3xl font-bold">' . count($calls) . '</p>', 'Calls shown') ?>
    <?= card('<p class="text-3xl font-bold text-red-400">' . count(array_filter($calls, fn($c) => $c['is_spoofed'])) . '</p>', 'AI voice (alert)') ?>
    <?= card('<p class="text-3xl font-bold text-emerald-400">' . count(array_filter($calls, fn($c) => in_array(verdictText($c), ['Human likely', 'AUTHENTIC'], true))) . '</p>', 'Human likely / no alert') ?>
</div>

<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <table class="w-full text-left text-sm">
        <tr class="text-xs text-slate-400"><th class="py-2">Call</th><th>User</th><th>Time (MYT / UTC)</th><th>Caller</th><th>Channel</th><th>Peak risk</th><th>Verdict</th><th></th></tr>
        <?php foreach ($calls as $c): ?>
        <tr class="border-t border-slate-800/60 font-mono text-xs">
            <td class="py-3 text-indigo-400">#<?= e($c['case_id']) ?></td>
            <td><?= e($c['userEmail']) ?></td>
            <td><?= e(showTimeBoth($c['timestamp_utc'])) ?></td>
            <td><?= e(($c['is_spoofed'] ? $c['phone'] : maskNumber($c['phone'])) . numberBadge($c)) ?></td>
            <td><?= e($c['channel'] . ($c['simulated'] ? ' (test)' : '')) ?></td>
            <td><?= showRisk($c['risk']) ?></td>
            <td><?= badge(verdictText($c)) ?></td>
            <td><a class="text-indigo-400 hover:underline" href="forensics.php?id=<?= urlencode($c['doc_id']) ?>">Analyse</a></td>
        </tr>
        <?php endforeach; ?>
    </table>
    <?php if (!$calls): ?><p class="text-center text-slate-400 p-4">No calls match. Users appear here after they share and you accept them (Permissions).</p><?php endif; ?>
</section>
<?php pageEnd();
