<?php
// case.php - one case: details, status, notes, evidence (hash + verify), custody, consent, report, export.
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$id = strtoupper(trim((string)($_GET['id'] ?? $_POST['case_id'] ?? '')));
$base = 'case.php?id=' . urlencode($id);

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $path = 'cases/' . rawurlencode($id);
    if (!csrfValid()) {
        flash('This form has expired. Please try again.', 'warning');
    } else {
        switch ($_POST['do'] ?? '') {
            case 'status':
                $r = backendRequest('POST', "$path/status", ['status' => $_POST['status'] ?? '']);
                $r ? flash('Status changed to ' . $r['status'] . '.') : flash('Not saved: ' . backendError(), 'warning');
                break;
            case 'note':
                $r = backendRequest('POST', "$path/notes", ['text' => trim($_POST['text'] ?? '')]);
                $r ? flash('Note added.') : flash('Note not added: ' . backendError(), 'warning');
                break;
            case 'verify':
                $r = backendRequest('POST', "$path/evidence/" . rawurlencode($_POST['evidence_id'] ?? '') . '/verify');
                if ($r) {
                    $_SESSION['verify'][$_POST['evidence_id']] = $r;
                    flash('Hash check: ' . strtoupper($r['status']) . '.', $r['status'] === 'match' ? 'success' : 'warning');
                } else {
                    flash('Check failed: ' . backendError(), 'warning');
                }
                break;
            case 'evidence':
                $r = backendRequest('POST', "$path/evidence", ['call_log_id' => $_POST['call_log_id'] ?? '']);
                $r ? flash("Evidence {$r['id']} acquired, SHA-256 {$r['sha256']}.") : flash('Not added: ' . backendError(), 'warning');
                break;
        }
    }
    header("Location: $base");
    exit;
}

$d = backendRequest('GET', 'cases/' . rawurlencode($id));
$actions = $d ? linkButton('api/export_pdf.php?id=' . urlencode($id), 'Forensic report (PDF)', 'fa-file-pdf', 'primary')
    . linkButton('api/export_custody.php?id=' . urlencode($id), 'Export case (ZIP + manifest)', 'fa-file-zipper') : '';
pageStart('Case ' . $id, $d ? $d['case']['title'] : 'Not available', $actions);
if (!$d) { pageEnd(); exit; }

$case = $d['case'];
$custody = $d['custody'];
$consent = $d['consent'];
$checks = $_SESSION['verify'] ?? [];
$input = 'bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200';
?>
<div class="grid grid-cols-1 xl:grid-cols-3 gap-5">
    <?php
    $statusForm = formStart('case.php', 'status', ['case_id' => $id], 'flex gap-2 items-center mt-3')
        . '<select name="status" class="' . $input . '">'
        . implode('', array_map(fn($s) => '<option ' . ($s === $case['status'] ? 'selected' : '') . '>' . $s . '</option>', ['open', 'under review', 'closed']))
        . '</select>' . button('Change status', '', 'ghost') . '</form>';
    echo card(kvRows([
        'Case ID' => $case['case_id'],
        'Status!' => badge($case['status']),
        'Investigator' => $case['investigator'],
        'Subject (app user)' => $case['user_email'],
        'Opened' => showTimeBoth($case['created_at']),
        'Last change' => showTimeBoth($case['updated_at'] ?? null),
    ]) . $statusForm, 'Case');

    $last = end($consent['events']) ?: null;
    $events = '';
    foreach ($consent['events'] as $ev) {
        $events .= '<tr class="border-t border-slate-800/60"><td class="py-1 pr-2">' . e(showTimeBoth($ev['at'])) . '</td><td class="pr-2">'
            . badge($ev['granted'] ? 'granted' : 'revoked') . '</td><td>' . e(implode(', ', $ev['scope']) ?: '—') . '</td></tr>';
    }
    echo card(kvRows([
        'Now!' => $last ? badge($last['granted'] ? 'granted' : 'withdrawn') : badge('no record'),
        'Shared with' => $last['investigator_email'] ?? '—',
        'Scope' => $last ? (implode(', ', $last['scope']) ?: '—') : '—',
        'History chain!' => badge($consent['chain']['ok'] ? 'intact' : 'broken at ' . $consent['chain']['broken_at']),
    ]) . '<table class="w-full text-xs font-mono mt-3">' . $events . '</table>'
       . '<p class="text-xs text-slate-500 mt-2">If the user withdraws consent, this case can no longer be opened.</p>', 'Consent record');

    $noteRows = '';
    foreach ($d['notes'] as $n) {
        $noteRows .= '<div class="border-t border-slate-800/60 py-2"><p class="text-[11px] text-slate-500 font-mono">' . e(showTimeBoth($n['at'])) . ' · ' . e($n['by'])
            . '</p><p class="text-sm text-slate-200 whitespace-pre-wrap">' . e($n['text']) . '</p></div>';
    }
    echo card('<div class="max-h-64 overflow-y-auto">' . ($noteRows ?: '<p class="text-sm text-slate-500">No notes yet.</p>') . '</div>'
        . formStart('case.php', 'note', ['case_id' => $id], 'mt-3 space-y-2')
        . '<textarea name="text" rows="3" maxlength="2000" required placeholder="Add a note (notes cannot be edited or deleted)" class="' . $input . ' w-full"></textarea>'
        . button('Add note', 'fa-pen') . '</form>', 'Notes');
    ?>
</div>

<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <h3 class="text-sm font-bold text-slate-200 mb-3">Evidence items</h3>
    <table class="w-full text-left text-xs">
        <tr class="text-slate-400"><th class="py-2">Evidence</th><th>Call</th><th>Verdict</th><th>Acquired (MYT / UTC) · by</th><th>SHA-256 at acquisition</th><th>Check</th></tr>
        <?php foreach ($d['evidence'] as $ev): $chk = $checks[$ev['id']] ?? null; ?>
        <tr class="border-t border-slate-800/60 align-top">
            <td class="py-3 font-mono"><?= e($ev['id']) ?></td>
            <td class="font-mono"><a class="text-indigo-400 hover:underline" href="forensics.php?id=<?= urlencode($ev['call_log_id']) ?>"><?= e($ev['row']['phone']) ?></a><br><span class="text-slate-500"><?= e($ev['channel']) ?> · <?= e(showTimeBoth($ev['row']['timestamp'])) ?></span></td>
            <td><?= badge(verdictText($ev['row'])) ?></td>
            <td class="font-mono"><?= e(showTimeBoth($ev['acquired_at'])) ?><br><span class="text-slate-500"><?= e($ev['acquired_by']) ?></span></td>
            <td class="font-mono break-all max-w-xs"><?= e($ev['sha256']) ?></td>
            <td>
                <?= formStart('case.php', 'verify', ['case_id' => $id, 'evidence_id' => $ev['id']]) . button('Verify hash', 'fa-fingerprint', 'ghost') . '</form>' ?>
                <?php if ($chk): ?>
                <div class="mt-2"><?= badge($chk['status']) ?><p class="text-[10px] text-slate-500 font-mono break-all mt-1">now: <?= e($chk['current_hash'] ?? '—') ?><br><?= e(showTimeBoth($chk['checked_at'])) ?></p></div>
                <?php endif; ?>
            </td>
        </tr>
        <?php endforeach; ?>
    </table>
    <?php
    // other calls of the same user that could be added
    $inCase = array_column($d['evidence'], 'call_log_id');
    $more = array_filter(getForensicCalls($case['user_email'], false), fn($c) => !in_array($c['doc_id'], $inCase, true));
    if ($more):
        echo formStart('case.php', 'evidence', ['case_id' => $id], 'flex gap-2 items-center mt-4')
            . '<select name="call_log_id" class="' . $input . ' w-96">';
        foreach ($more as $c) {
            echo '<option value="' . e($c['doc_id']) . '">' . e(showTimeBoth($c['timestamp_utc']) . ' · ' . $c['phone'] . ' · ' . verdictText($c)) . '</option>';
        }
        echo '</select>' . button('Add call as evidence', 'fa-plus', 'ghost') . '</form>';
    endif;
    ?>
    <p class="text-xs text-slate-500 mt-2">Hash = SHA-256 of the call log as canonical JSON (sorted keys, UTC times), frozen at acquisition.
        Verify recomputes it from the live call log: <b>match</b> = unchanged, <b>modified</b> = changed since acquisition.</p>
</section>

<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
    <h3 class="text-sm font-bold text-slate-200 mb-3">Block a number from this case</h3>
    <?= blockNumberForm(array_map(fn($ev) => $ev['row']['phone'], $d['evidence']), [$id], 'case', $id)
        ?: '<p class="text-sm text-slate-500">No caller numbers in the evidence.</p>' ?>
</section>

<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <div class="flex items-center justify-between mb-3">
        <h3 class="text-sm font-bold text-slate-200">Chain of custody</h3>
        <span><?= badge($custody['chain']['ok'] ? 'intact' : 'broken at entry ' . $custody['chain']['broken_at']) ?> <span class="text-xs text-slate-500"><?= (int)$custody['chain']['entries'] ?> entries, append-only</span></span>
    </div>
    <?php include 'templates/custody_table.php'; ?>
</section>
<?php pageEnd();
