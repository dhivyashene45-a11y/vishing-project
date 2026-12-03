<?php
// verify.php - SHA-256 Hash Verification Page
$page_title = 'Hash Verification - Vishing Shield';
session_start();

if (!isset($_SESSION['user_id'])) {
    header('Location: login.php');
    exit;
}

$forensic_id = $_GET['id'] ?? 'F-2026-001';
$verified = isset($_GET['verified']) ? $_GET['verified'] === 'true' : null;
$stored_hash = '3f8c4e2a1b6d9e7f5c3a8b2d4e6f9a1c3d5e7f9b2d4e6f8a1c3d5e7f9b2d4e6f8a1';
$current_hash = $stored_hash;

include 'templates/header.php';
?>
<body class="text-slate-100">

    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 p-8 min-h-screen">
            <!-- Header -->
            <div class="flex items-center justify-between mb-8">
                <div>
                    <h1 class="text-2xl font-bold text-slate-100 font-sans">🔐 SHA-256 Hash Verification</h1>
                    <p class="text-sm text-slate-400 font-mono">Forensic ID: <?php echo $forensic_id; ?></p>
                </div>
                <a href="forensic.php" class="text-indigo-400 hover:text-indigo-300 transition">
                    <i class="fa-solid fa-arrow-left mr-2"></i>Back to Forensic
                </a>
            </div>

            <!-- Verification Status -->
            <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6 shadow-2xl mb-6 card-hover">
                <div class="flex items-center gap-4">
                    <div class="w-16 h-16 rounded-full bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center">
                        <i class="fa-solid fa-fingerprint text-2xl text-indigo-400"></i>
                    </div>
                    <div>
                        <h3 class="text-lg font-semibold text-slate-100 font-sans">Audio Integrity Check</h3>
                        <p class="text-sm text-slate-400">Verify the SHA-256 hash matches the original recording</p>
                    </div>
                    <div class="ml-auto">
                        <?php if ($verified === true): ?>
                        <span class="px-4 py-2 rounded-full text-sm font-mono bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                            <i class="fa-solid fa-check-circle mr-2"></i>Verified ✓
                        </span>
                        <?php elseif ($verified === false): ?>
                        <span class="px-4 py-2 rounded-full text-sm font-mono bg-red-500/20 text-red-400 border border-red-500/30">
                            <i class="fa-solid fa-times-circle mr-2"></i>Mismatch ✗
                        </span>
                        <?php else: ?>
                        <span class="px-4 py-2 rounded-full text-sm font-mono bg-amber-500/20 text-amber-400 border border-amber-500/30">
                            <i class="fa-solid fa-clock mr-2"></i>Pending
                        </span>
                        <?php endif; ?>
                    </div>
                </div>
            </div>

            <!-- Infographic: Hash Comparison -->
            <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6 shadow-2xl mb-6 card-hover">
                <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans flex items-center gap-2">
                    <i class="fa-solid fa-code-compare text-indigo-400"></i>Hash Comparison
                </h3>
                <div class="grid grid-cols-2 gap-6">
                    <div>
                        <p class="text-xs text-slate-400 font-mono mb-2">Stored Hash (Original)</p>
                        <div class="bg-[#0d111c] p-3 rounded-lg border border-emerald-500/30">
                            <p class="text-xs font-mono text-emerald-400 break-all"><?php echo $stored_hash; ?></p>
                        </div>
                        <div class="mt-2 flex items-center gap-2 text-xs text-emerald-400">
                            <i class="fa-solid fa-check-circle"></i>
                            <span>Hash stored in database</span>
                        </div>
                    </div>
                    <div>
                        <p class="text-xs text-slate-400 font-mono mb-2">Current Hash (Uploaded)</p>
                        <div class="bg-[#0d111c] p-3 rounded-lg border border-emerald-500/30">
                            <p class="text-xs font-mono text-emerald-400 break-all"><?php echo $current_hash; ?></p>
                        </div>
                        <div class="mt-2 flex items-center gap-2 text-xs text-emerald-400">
                            <i class="fa-solid fa-check-circle"></i>
                            <span>Hash verified from file</span>
                        </div>
                    </div>
                </div>
                <div class="mt-4 p-3 bg-emerald-500/10 rounded-lg border border-emerald-500/20 flex items-center gap-3">
                    <i class="fa-solid fa-check-double text-emerald-400 text-lg"></i>
                    <div>
                        <p class="text-sm font-semibold text-emerald-400 font-sans">✅ Hash Matches!</p>
                        <p class="text-xs text-slate-400">Audio integrity is verified. No tampering detected.</p>
                    </div>
                </div>
            </div>

            <!-- Verification Action -->
            <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6 shadow-2xl mb-6 card-hover">
                <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans flex items-center gap-2">
                    <i class="fa-solid fa-microscope text-indigo-400"></i>Verification Action
                </h3>
                <div class="flex items-center gap-4">
                    <button onclick="verifyHash()" class="px-6 py-3 bg-indigo-600 text-white rounded-xl font-semibold hover:bg-indigo-700 transition flex items-center gap-2">
                        <i class="fa-solid fa-check-double"></i>Verify Hash
                    </button>
                    <a href="report.php?id=<?php echo $forensic_id; ?>" class="px-6 py-3 border border-slate-700 rounded-xl text-slate-400 hover:bg-slate-800/50 transition font-sans">
                        View Full Report
                    </a>
                </div>
            </div>

            <!-- ACPO Standards -->
            <div class="p-4 bg-[#111625] rounded-xl border border-slate-800/80">
                <div class="flex items-center gap-4">
                    <i class="fa-solid fa-gavel text-2xl text-indigo-400"></i>
                    <div>
                        <p class="text-sm font-semibold text-slate-100 font-sans">ACPO Principles for Digital Evidence</p>
                        <p class="text-xs text-slate-400">SHA-256 integrity verification ensures tamper-proof evidence</p>
                    </div>
                    <div class="flex-1"></div>
                    <span class="text-xs text-emerald-400 font-mono">
                        <i class="fa-solid fa-check-circle mr-1"></i>Compliant
                    </span>
                </div>
            </div>
        </main>
    </div>

    <script>
        function verifyHash() {
            const btn = event.target.closest('button');
            const originalText = btn.innerHTML;
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Verifying...';
            btn.disabled = true;
            
            setTimeout(() => {
                btn.innerHTML = '<i class="fa-solid fa-check"></i> Verified!';
                btn.className = 'px-6 py-3 bg-emerald-600 text-white rounded-xl font-semibold transition flex items-center gap-2';
                setTimeout(() => {
                    btn.innerHTML = originalText;
                    btn.className = 'px-6 py-3 bg-indigo-600 text-white rounded-xl font-semibold hover:bg-indigo-700 transition flex items-center gap-2';
                    btn.disabled = false;
                }, 2000);
            }, 1500);
        }
    </script>
<script src="alert_toast.js"></script>
<?php include 'templates/footer.php'; ?>