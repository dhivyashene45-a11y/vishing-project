<?php
// model_status.php - DEBUG VERSION
error_reporting(E_ALL);
ini_set('display_errors', 1);
ini_set('display_startup_errors', 1);

echo "<!-- DEBUG: Starting model_status.php -->\n";

$page_title = 'Model Status - Vishing Shield';

echo "<!-- DEBUG: Loading config.php -->\n";
require_once 'config.php';

echo "<!-- DEBUG: Checking auth -->\n";
if (!isset($_SESSION['investigator_logged_in']) || $_SESSION['investigator_logged_in'] !== true) {
    echo "<!-- DEBUG: Not logged in, would redirect -->\n";
    header('Location: login.php');
    exit;
}
echo "<!-- DEBUG: Auth OK -->\n";

$pending_notifications = $pending_notifications ?? [];

$model_metrics = [
    'accuracy'       => 92.3,
    'f1_score'       => 91.7,
    'precision'      => 90.2,
    'recall'         => 89.8,
    'eer'            => 2.41,
    'auc_roc'        => 95.6,
    'inference_time' => 142,
    'model_size'     => '345MB',
    'quantized_size' => '78MB',
    'training_epochs' => 5,
    'training_samples' => 24500,
    'validation_samples' => 3200,
];

$recent_predictions = [
    ['sample' => 'ASVspoof_001', 'prediction' => 'Synthetic', 'actual' => 'Synthetic', 'confidence' => 94.2],
    ['sample' => 'FoR_045',      'prediction' => 'Human',     'actual' => 'Human',     'confidence' => 91.5],
    ['sample' => 'ASVspoof_023', 'prediction' => 'Human',     'actual' => 'Synthetic', 'confidence' => 67.3],
    ['sample' => 'FoR_089',      'prediction' => 'Human',     'actual' => 'Human',     'confidence' => 93.8],
    ['sample' => 'Test_012',     'prediction' => 'Synthetic', 'actual' => 'Synthetic', 'confidence' => 96.1],
];

echo "<!-- DEBUG: Before header.php -->\n";
include 'templates/header.php';
echo "<!-- DEBUG: After header.php -->\n";
?>
<body class="text-slate-100">
    <div class="flex">
        <?php 
        echo "<!-- DEBUG: Before sidebar.php -->\n";
        include 'templates/sidebar.php'; 
        echo "<!-- DEBUG: After sidebar.php -->\n";
        ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">🤖 Model Performance Dashboard</h2>
                    <p class="text-xs text-slate-400 font-mono">Wav2Vec2 Fine-tuned • ONNX Runtime • INT8 Quantized</p>
                </div>
                <div class="flex items-center gap-3">
                    <span class="px-3 py-1.5 text-xs font-mono font-semibold rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                        <i class="fa-solid fa-circle text-[8px] mr-2 animate-pulse"></i>Model Ready
                    </span>
                </div>
            </header>

            <div class="p-6 space-y-6 max-w-7xl">
                <!-- Metric Cards -->
                <div class="grid grid-cols-4 gap-4">
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">Accuracy</p>
                        <p class="text-3xl font-bold text-emerald-400 font-mono mt-2"><?= $model_metrics['accuracy'] ?>%</p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">F1 Score</p>
                        <p class="text-3xl font-bold text-emerald-400 font-mono mt-2"><?= $model_metrics['f1_score'] ?>%</p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">EER</p>
                        <p class="text-3xl font-bold text-indigo-400 font-mono mt-2"><?= $model_metrics['eer'] ?>%</p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-slate-800/80">
                        <p class="text-xs text-slate-400 font-mono uppercase">AUC-ROC</p>
                        <p class="text-3xl font-bold text-purple-400 font-mono mt-2"><?= $model_metrics['auc_roc'] ?>%</p>
                    </div>
                </div>

                <!-- Model Info -->
                <div class="grid grid-cols-2 gap-6">
                    <div class="bg-[#111625] rounded-2xl p-6 border border-slate-800/80">
                        <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans">Model Configuration</h3>
                        <div class="space-y-3 text-sm">
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Architecture</span>
                                <span class="font-mono text-slate-200">Wav2Vec2-Base-960h</span>
                            </div>
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Framework</span>
                                <span class="font-mono text-slate-200">PyTorch → ONNX (INT8)</span>
                            </div>
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Training Epochs</span>
                                <span class="font-mono text-slate-200"><?= $model_metrics['training_epochs'] ?></span>
                            </div>
                            <div class="flex justify-between py-2">
                                <span class="text-slate-400">Training Samples</span>
                                <span class="font-mono text-slate-200"><?= number_format($model_metrics['training_samples']) ?></span>
                            </div>
                        </div>
                    </div>

                    <div class="bg-[#111625] rounded-2xl p-6 border border-slate-800/80">
                        <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans">Performance Metrics</h3>
                        <div class="space-y-3 text-sm">
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Precision</span>
                                <span class="font-mono text-slate-200"><?= $model_metrics['precision'] ?>%</span>
                            </div>
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Recall</span>
                                <span class="font-mono text-slate-200"><?= $model_metrics['recall'] ?>%</span>
                            </div>
                            <div class="flex justify-between py-2 border-b border-slate-800/40">
                                <span class="text-slate-400">Inference Time</span>
                                <span class="font-mono text-amber-400"><?= $model_metrics['inference_time'] ?>ms</span>
                            </div>
                            <div class="flex justify-between py-2">
                                <span class="text-slate-400">Quantized Size</span>
                                <span class="font-mono text-emerald-400"><?= $model_metrics['quantized_size'] ?> (-77%)</span>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Recent Predictions -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800">
                        <h3 class="text-sm font-bold text-slate-100 font-sans">Recent Prediction Samples</h3>
                    </div>
                    <table class="w-full text-left">
                        <thead class="bg-[#0d111c] border-b border-slate-800">
                            <tr class="text-[11px] uppercase tracking-wider text-slate-400 font-mono">
                                <th class="py-3 px-6">Sample</th>
                                <th class="py-3 px-6">Prediction</th>
                                <th class="py-3 px-6">Actual</th>
                                <th class="py-3 px-6">Confidence</th>
                                <th class="py-3 px-6">Status</th>
                            </tr>
                        </thead>
                        <tbody class="divide-y divide-slate-800/60">
                            <?php foreach ($recent_predictions as $pred): ?>
                            <tr class="hover:bg-slate-800/30 transition">
                                <td class="py-3 px-6 font-mono text-xs text-slate-300"><?= $pred['sample'] ?></td>
                                <td class="py-3 px-6">
                                    <span class="px-2 py-0.5 text-xs font-mono rounded <?= $pred['prediction'] === 'Synthetic' ? 'bg-red-500/20 text-red-400' : 'bg-emerald-500/20 text-emerald-400'; ?>">
                                        <?= $pred['prediction'] ?>
                                    </span>
                                </td>
                                <td class="py-3 px-6">
                                    <span class="px-2 py-0.5 text-xs font-mono rounded <?= $pred['actual'] === 'Synthetic' ? 'bg-red-500/20 text-red-400' : 'bg-emerald-500/20 text-emerald-400'; ?>">
                                        <?= $pred['actual'] ?>
                                    </span>
                                </td>
                                <td class="py-3 px-6 font-mono text-sm text-slate-300"><?= $pred['confidence'] ?>%
                                <td class="py-3 px-6">
                                    <span class="px-2 py-0.5 text-xs font-mono rounded <?= $pred['prediction'] === $pred['actual'] ? 'bg-emerald-500/20 text-emerald-400' : 'bg-red-500/20 text-red-400'; ?>">
                                        <?= $pred['prediction'] === $pred['actual'] ? '✅ Correct' : '❌ Incorrect' ?>
                                    </span>
                                </td>
                            </tr>
                            <?php endforeach; ?>
                        </tbody>
                    </table>
                </div>

                <!-- ACPO -->
                <div class="p-4 bg-[#111625] rounded-xl border border-slate-800/80 flex items-center gap-4">
                    <i class="fa-solid fa-gavel text-2xl text-indigo-400"></i>
                    <div>
                        <p class="text-sm font-semibold text-slate-100 font-sans">ACPO Compliance</p>
                        <p class="text-xs text-slate-400">Digital evidence handling standards applied</p>
                    </div>
                    <div class="flex-1"></div>
                    <span class="text-xs text-emerald-400 font-mono">
                        <i class="fa-solid fa-check-circle mr-1"></i>Compliant
                    </span>
                </div>
            </div>
        </main>
    </div>
    <script src="alert_toast.js"></script>
    </body>
<?php 
echo "<!-- DEBUG: Before footer.php -->\n";
include 'templates/footer.php'; 
echo "<!-- DEBUG: After footer.php -->\n";
?>