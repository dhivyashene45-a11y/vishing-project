<?php
// forensics.php - analysis of one call: score over time, window scores, timeline, quality, explanation.
require_once 'config.php';
require_once 'templates/layout.php';
checkInvestigatorAuth();

$id = (string)($_GET['id'] ?? $_POST['call_log_id'] ?? '');

if ($_SERVER['REQUEST_METHOD'] === 'POST' && ($_POST['do'] ?? '') === 'open_case') {
    if (!csrfValid()) {
        flash('This form has expired. Please try again.', 'warning');
    } else {
        $case = backendRequest('POST', 'cases', ['call_log_id' => $id, 'title' => trim($_POST['title'] ?? '')]);
        if ($case) {
            flash("Case {$case['case_id']} opened. The call log was hashed (SHA-256) at acquisition.");
            header('Location: case.php?id=' . urlencode($case['case_id']));
            exit;
        }
        flash('Case not opened: ' . backendError(), 'warning');
    }
    header('Location: forensics.php?id=' . urlencode($id));
    exit;
}

if ($id === '') {               // no call chosen: the newest flagged call, or the call list
    $flagged = getForensicCalls('All users', true);
    header('Location: ' . ($flagged ? 'forensics.php?id=' . urlencode($flagged[0]['doc_id']) : 'calls.php'));
    exit;
}
$d = backendRequest('GET', 'calls/' . rawurlencode($id));
pageStart('Call Analysis', $d ? '#' . $d['row']['case_id'] . ' · ' . $d['row']['phone'] : 'Call not available');
if (!$d) { pageEnd(); exit; }

$row = $d['row'];
$a = $d['analysis'];
$a['windows'] = array_map(fn($w) => $w + ['risk' => null, 'window_margin' => null, 'good_seconds' => null, 'snr_db' => null, 'loss' => null], $a['windows'] ?? []);
$q = $a['quality'];
$ex = $a['explanation'];
$thr = $a['threshold'];
$thrLo = $thr ? log($thr / (1 - $thr)) : null;
$chart = array_map(fn($w) => ['t' => $w['t'], 'risk' => $w['risk'], 'm' => $w['window_margin']], $a['windows']);
?>
<div class="grid grid-cols-1 xl:grid-cols-3 gap-5">
    <?= card(kvRows([
        'User' => $d['owner']['email'],
        'Caller' => $row['phone'] . numberBadge($row),
        'Time' => showTimeBoth($row['timestamp']),
        'Channel' => $row['channel'] . ($row['simulated'] ? ' (simulated test call)' : ''),
        'Verdict!' => badge(verdictText($row)),
        'Peak / call risk' => showRisk($row['risk']) . ' / ' . ($a['call_risk'] !== null ? round($a['call_risk'] * 100, 1) . '%' : '—'),
        'Reason' => $row['reason'] ?: '—',
    ]), 'Call') ?>
    <?= card(kvRows([
        'Model version' => $a['model_version'] ?? '—',
        'Profile' => $a['calibration_profile'] ?? '—',
        'Threshold P(AI)' => $thr !== null ? sprintf('%.4f (log-odds %+.2f)', $thr, $thrLo) : '— (not recorded for this call)',
        'Decision rule' => $a['alert_rule'] ?: '—',
        'Checks made' => $row['analyses'] ?? '—',
    ]), 'Model') ?>
    <?= card(kvRows([
        'Clear speech scored' => $q['good_speech_seconds'] !== null ? $q['good_speech_seconds'] . ' s' : '—',
        'Quiet updates (not scored)' => $q['quiet_updates'] ?? '—',
        'Poor-audio updates (not scored)' => $q['poor_updates'] ?? '—',
        'Packet loss mean / max' => $q['loss_pct_mean'] !== null ? $q['loss_pct_mean'] . '% / ' . $q['loss_pct_max'] . '%' : '—',
        'Lowest MOS' => $q['mos_min'] ?? '—',
    ]), 'Audio quality') ?>
</div>

<?php
$caseLinks = $d['cases'] ? implode(' ', array_map(fn($c) => '<a class="text-indigo-400 hover:underline font-mono" href="case.php?id=' . urlencode($c) . '">' . e($c) . '</a>', array_unique($d['cases']))) : '';
echo card(
    ($caseLinks ? '<p class="text-sm text-slate-300 mb-3">Evidence in case ' . $caseLinks . '</p>' : '')
    . formStart('forensics.php', 'open_case', ['call_log_id' => $id], 'flex flex-wrap gap-2 items-center')
    . '<input name="title" maxlength="120" placeholder="Case title (optional)" class="bg-[#0d111c] border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 w-80">'
    . button('Open new case with this call', 'fa-folder-plus') . '</form>'
    . '<p class="text-xs text-slate-500 mt-2">Opening a case freezes this call log and records its SHA-256 hash and the first custody entry.</p>',
    'Case');
?>

<?php if ($chart): ?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
    <h3 class="text-sm font-bold text-slate-200 mb-1">Score over time</h3>
    <p class="text-xs text-slate-500 mb-3">Bars: margin of each newest 4 s window (log-odds minus the threshold; above 0 = AI side). Line: call-level risk (median of all windows so far).</p>
    <div style="height:280px"><canvas id="scoreChart"></canvas></div>
</section>
<script>
(() => {
    const d = <?= json_encode($chart) ?>;
    new Chart(document.getElementById('scoreChart'), {
        data: {
            labels: d.map(x => x.t + ' s'),
            datasets: [
                {type: 'bar', label: 'Window margin', data: d.map(x => x.m), yAxisID: 'm',
                 backgroundColor: d.map(x => x.m === null ? '#475569' : x.m >= 0 ? 'rgba(239,68,68,.6)' : 'rgba(16,185,129,.6)')},
                {type: 'line', label: 'Call risk %', data: d.map(x => x.risk === null ? null : 100 * x.risk), yAxisID: 'r',
                 borderColor: '#818cf8', tension: .25, pointRadius: 2},
            ],
        },
        options: {maintainAspectRatio: false, color: '#cbd5e1',
            scales: {m: {position: 'left', title: {display: true, text: 'margin'}, ticks: {color: '#94a3b8'}, grid: {color: '#1e293b'}},
                     r: {position: 'right', min: 0, max: 100, title: {display: true, text: 'risk %'}, ticks: {color: '#94a3b8'}, grid: {display: false}},
                     x: {title: {display: true, text: 'seconds of audio'}, ticks: {color: '#94a3b8'}, grid: {color: '#1e293b'}}}},
    });
})();
</script>
<?php endif; ?>

<div class="grid grid-cols-1 xl:grid-cols-2 gap-5">
    <?php
    if ($ex) {
        $top = '';
        foreach ($ex['top_windows'] as $w) {
            $top .= '<tr class="border-t border-slate-800/60"><td class="py-1">' . e($w['t']) . ' s</td><td>' . sprintf('%+.2f', $w['window_margin'])
                . '</td><td>' . sprintf('%+.3f', $w['effect']) . '</td></tr>';
        }
        echo card('<p class="text-sm text-slate-200 mb-3">' . e($ex['text']) . '</p>'
            . '<p class="text-xs text-slate-500 mb-2">Method: ' . e($ex['method']) . '. Effect = call score with all windows minus call score without that window. '
            . 'The call audio is not kept, so audio-level SHAP/LIME cannot be computed after the call.</p>'
            . '<table class="w-full text-xs font-mono"><tr class="text-slate-400"><th class="text-left py-1">Window end</th><th class="text-left">Margin</th><th class="text-left">Effect</th></tr>' . $top . '</table>',
            'Explanation (most influential windows)');
    } else {
        echo card('<p class="text-sm text-slate-400">No window scores were recorded for this call (SIM calls and in-app calls before 7 Dec 2026), so no explanation can be given.</p>', 'Explanation');
    }

    $tl = '';
    foreach ($a['timeline'] as $ev) {
        $tl .= '<tr class="border-t border-slate-800/60 align-top"><td class="py-1 pr-3 whitespace-nowrap">' . e(showTimeBoth($ev['at']))
            . (!empty($ev['approx']) ? ' <span class="text-slate-500">≈</span>' : '') . '</td><td class="pr-3">' . badge($ev['kind']) . '</td><td>' . e($ev['detail']) . '</td></tr>';
    }
    echo card('<div class="max-h-96 overflow-y-auto"><table class="w-full text-xs font-mono">' . $tl . '</table></div>'
        . '<p class="text-xs text-slate-500 mt-2">≈ score updates are placed at call start + seconds of audio.</p>', 'Call timeline');
    ?>
</div>

<?php if ($a['windows']): ?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 overflow-x-auto">
    <h3 class="text-sm font-bold text-slate-200 mb-3">Window scores</h3>
    <table class="w-full text-xs font-mono text-left">
        <tr class="text-slate-400"><th class="py-1">Audio (s)</th><th>Window margin</th><th>Side</th><th>Call risk</th><th>Clear speech so far</th><th>SNR</th><th>Packet loss</th></tr>
        <?php foreach ($a['windows'] as $w): ?>
        <tr class="border-t border-slate-800/60">
            <td class="py-1"><?= e($w['t']) ?></td>
            <td><?= $w['window_margin'] === null ? '—' : sprintf('%+.2f', $w['window_margin']) ?></td>
            <td><?= $w['window_margin'] === null ? '—' : ($w['window_margin'] >= 0 ? '<span class="text-red-400">AI</span>' : '<span class="text-emerald-400">human</span>') ?></td>
            <td><?= $w['risk'] === null ? '—' : round($w['risk'] * 100, 1) . '%' ?></td>
            <td><?= $w['good_seconds'] === null ? '—' : e($w['good_seconds']) . ' s' ?></td>
            <td><?= $w['snr_db'] === null ? '—' : e($w['snr_db']) . ' dB' ?></td>
            <td><?= $w['loss'] === null ? '—' : e($w['loss']) . '%' ?></td>
        </tr>
        <?php endforeach; ?>
    </table>
</section>
<?php endif; ?>
<section class="bg-[#111625] rounded-xl border border-slate-800/80 p-5">
    <h3 class="text-sm font-bold text-slate-200 mb-3">Block the caller's number</h3>
    <?= blockNumberForm([$row['phone']], $d['cases'], 'forensics', $id) ?: '<p class="text-sm text-slate-500">No caller number recorded for this call.</p>' ?>
</section>
<?php pageEnd();
