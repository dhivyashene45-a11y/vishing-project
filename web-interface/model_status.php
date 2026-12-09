<?php
$page_title = 'Model Status - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();
$m = backendRequest('GET', 'model') ?? [];
include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>
        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 px-6 py-4 border-b border-slate-800/80 sticky top-0 z-10">
                <h2 class="text-xl font-bold text-slate-100">Model Status</h2>
                <p class="text-xs text-slate-400 font-mono">Measured results from the saved evaluation files</p>
            </header>
            <?= backendNotice() ?>
            <div class="p-6 space-y-5 max-w-5xl">
                <div class="grid grid-cols-2 gap-5">
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                        <h3 class="font-bold mb-2">Dataset test</h3>
                        <?php if (empty($m['dataset_test'])): ?><p class="text-slate-400">No saved results.</p>
                        <?php else: foreach (['n' => 'Files tested', 'auc' => 'AUC', 'eer' => 'EER', 'accuracy' => 'Accuracy', 'accuracy_at_calibrated_threshold' => 'Accuracy', 'false_positive_rate' => 'Real voices flagged', 'false_positive_rate_real_flagged' => 'Real voices flagged', 'false_negative_rate' => 'AI voices missed', 'false_negative_rate_fake_missed' => 'AI voices missed'] as $key => $label): if (isset($m['dataset_test'][$key])): $v = $m['dataset_test'][$key]; ?>
                        <div class="flex justify-between py-2 border-b border-slate-800/40"><span class="text-slate-400"><?= $label ?></span><span class="font-mono"><?= $key === 'n' ? (int)$v : ($key === 'auc' ? round($v, 3) : round($v * 100, 1) . '%') ?></span></div>
                        <?php endif; endforeach; endif; ?>
                    </div>
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                        <h3 class="font-bold mb-2">Phone speaker test</h3>
                        <?php if (empty($m['device_test'])): ?><p class="text-slate-400">No saved results.</p>
                        <?php else: foreach (['n' => 'Files tested', 'auc' => 'AUC', 'eer' => 'EER', 'accuracy' => 'Accuracy', 'accuracy_at_calibrated_threshold' => 'Accuracy', 'false_positive_rate' => 'Real voices flagged', 'false_positive_rate_real_flagged' => 'Real voices flagged', 'false_negative_rate' => 'AI voices missed', 'false_negative_rate_fake_missed' => 'AI voices missed'] as $key => $label): if (isset($m['device_test'][$key])): $v = $m['device_test'][$key]; ?>
                        <div class="flex justify-between py-2 border-b border-slate-800/40"><span class="text-slate-400"><?= $label ?></span><span class="font-mono"><?= $key === 'n' ? (int)$v : ($key === 'auc' ? round($v, 3) : round($v * 100, 1) . '%') ?></span></div>
                        <?php endif; endforeach; endif; ?>
                    </div>
                </div>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 text-sm">
                    <h3 class="font-bold mb-2">Running model</h3>
                    <?php if (empty($m['model'])): ?><p class="text-slate-400">The model is not loaded.</p>
                    <?php else: ?>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Version</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($m['model']['model_version'])) ?></span></div>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">File</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)($m['model']['model_file'])) ?></span></div>
                    <?php foreach (($m['model']['models'] ?? []) as $name => $model): ?>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Model: <?= htmlspecialchars($name) ?> channel</span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)$model) ?></span></div>
                    <?php endforeach; ?>
                    <?php if (!empty($m['model']['voip_profile'])): $vp = $m['model']['voip_profile']; ?>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">VoIP rule</span><span class="font-mono text-slate-200 break-all">median of the call, at least <?= (int)$vp['min_good_seconds'] ?> s clear speech; not scored below <?= (int)$vp['min_snr_db'] ?> dB SNR or above <?= (int)$vp['max_loss_pct'] ?>% loss; verdicts <?= $vp['verdict_enabled'] ? 'on' : 'off' ?></span></div>
                    <?php endif; ?>
                    <?php foreach ($m['model']['calibration_profiles'] as $name => $t): ?>
                    <div class="flex justify-between gap-6 py-2 border-b border-slate-800/40"><span class="text-slate-400">Threshold: <?= htmlspecialchars($name) ?></span><span class="font-mono text-slate-200 break-all"><?= htmlspecialchars((string)(round($t, 4))) ?></span></div>
                    <?php endforeach; endif; ?>
                </div>
            </div>
        </main>
    </div>
<script src="live.js"></script>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>
