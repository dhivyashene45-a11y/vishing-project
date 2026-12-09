<?php
// blocklist.php - numbers blocked for every app user (backend: scam_numbers). Block / unblock are
// written to the audit trail and, when a case is given, to that case's chain of custody.
// The "Block number" forms on the call and case pages post here too.
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

/** Where to go after a form: this page, or the call / case page the form was on. */
function blocklistBack(): string {
    $page = (string)($_POST['back_page'] ?? '');
    $id = (string)($_POST['back_id'] ?? '');
    if ($page === 'forensics' && $id !== '') return 'forensics.php?id=' . urlencode($id);
    if ($page === 'case' && $id !== '') return 'case.php?id=' . urlencode($id);
    return 'blocklist.php';
}

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!csrfValid()) {
        flash('This form has expired. Please try again.', 'warning');
    } elseif (($_POST['do'] ?? '') === 'block') {
        $r = backendRequest('POST', 'blocklist', [
            'number' => trim((string)($_POST['number'] ?? '')),
            'reason' => trim((string)($_POST['reason'] ?? '')),
            'case_id' => trim((string)($_POST['case_id'] ?? '')),
            'review_date' => trim((string)($_POST['review_date'] ?? '')),
        ]);
        $r ? flash("{$r['number']} is blocked for all app users" . ($r['caseId'] ? " (case {$r['caseId']})" : '') . '.')
           : flash('Not blocked: ' . backendError(), 'warning');
    } elseif (($_POST['do'] ?? '') === 'unblock') {
        $number = (string)($_POST['number'] ?? '');
        $r = backendRequest('POST', 'blocklist/' . rawurlencode($number) . '/unblock',
            ['reason' => trim((string)($_POST['reason'] ?? ''))]);
        $r ? flash("$number is unblocked.") : flash('Not unblocked: ' . backendError(), 'warning');
    }
    header('Location: ' . blocklistBack());
    exit;
}

$rows = backendRequest('GET', 'blocklist');
$input = 'bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200';
$today = date('Y-m-d');
pageStart('Blocklist', 'Numbers flagged by an investigator. App users\' phones reject these calls before they ring '
    . '(each user can still allow a number on their own phone). Every change is in the audit trail.');
?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
    <h3 class="text-sm font-bold text-slate-200 mb-3">Block a number</h3>
    <?= formStart('blocklist.php', 'block', [], 'grid grid-cols-1 md:grid-cols-5 gap-3 items-end') ?>
        <label class="text-xs text-slate-400">Number<input name="number" required maxlength="40" placeholder="+60 12-345 6789" class="<?= $input ?> block w-full mt-1"></label>
        <label class="text-xs text-slate-400 md:col-span-2">Reason<input name="reason" required minlength="3" maxlength="200" placeholder="e.g. impersonates a bank, 3 victims" class="<?= $input ?> block w-full mt-1"></label>
        <label class="text-xs text-slate-400">Case ID (optional)<input name="case_id" maxlength="40" placeholder="VS-2026-0001" class="<?= $input ?> block w-full mt-1"></label>
        <label class="text-xs text-slate-400">Review date (optional)<input type="date" name="review_date" min="<?= e($today) ?>" class="<?= $input ?> block w-full mt-1"></label>
        <div class="md:col-span-5"><?= button('Block number', 'fa-ban', 'warn') ?></div>
    </form>
</section>

<?php if ($rows !== null): ?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <h3 class="text-sm font-bold text-slate-200 mb-3"><?= count($rows) ?> blocked number<?= count($rows) === 1 ? '' : 's' ?></h3>
    <table class="w-full text-left text-xs">
        <tr class="text-slate-400"><th class="py-2">Number</th><th>Reason</th><th>Case</th><th>Investigator</th><th>Blocked (MYT / UTC)</th><th>Review</th><th></th></tr>
        <?php foreach ($rows as $r): $due = $r['reviewDate'] && $r['reviewDate'] <= $today; ?>
        <tr class="border-t border-slate-800/60 align-top">
            <td class="py-3 font-mono"><?= e($r['number']) ?></td>
            <td class="pr-2"><?= e($r['reason']) ?></td>
            <td class="font-mono"><?= $r['caseId'] ? '<a class="text-indigo-400 hover:underline" href="case.php?id=' . urlencode($r['caseId']) . '">' . e($r['caseId']) . '</a>' : '—' ?></td>
            <td class="pr-2"><?= e($r['investigator']) ?></td>
            <td class="font-mono whitespace-nowrap pr-2"><?= e(showTimeBoth($r['blockedAt'])) ?></td>
            <td class="font-mono"><?= $r['reviewDate'] ? e($r['reviewDate']) . ($due ? ' ' . badge('review due') : '') : '—' ?></td>
            <td>
                <?= formStart('blocklist.php', 'unblock', ['number' => $r['number']], 'flex gap-2')
                    . '<input name="reason" maxlength="200" placeholder="Reason (optional)" class="' . $input . ' w-40">'
                    . button('Unblock', 'fa-unlock', 'ghost') . '</form>' ?>
            </td>
        </tr>
        <?php endforeach; ?>
        <?php if (!$rows): ?><tr><td colspan="7" class="py-3 text-slate-500">No blocked numbers.</td></tr><?php endif; ?>
    </table>
</section>
<?php endif;
pageEnd();
