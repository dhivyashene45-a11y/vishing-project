<?php
// report.php - Privacy-Preserving User Summary Forensic Report
$page_title = 'Forensic Summary Report - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];

// Fetch all accepted user emails for the user selector
$acceptedEmails = function_exists('getAcceptedUserEmails') ? getAcceptedUserEmails() : [];
$selectedEmail  = $_GET['user_email'] ?? (!empty($acceptedEmails) ? $acceptedEmails[0] : 'Default Case');

$isAuthorized = ($selectedEmail === 'Default Case')
    ? !empty($acceptedEmails)
    : isCaseAuthorized($selectedEmail);

// Fetch ALL calls (both spoofed and normal) for the authorized user
$allUserCalls = $isAuthorized ? getForensicCalls($selectedEmail, false) : [];

// Privacy helper: mask third-party numbers for normal/authentic calls
function maskThirdPartyNumber(string $phone): string {
    $clean = trim($phone);
    $len = strlen($clean);
    if ($len <= 4) {
        return str_repeat('*', $len);
    }
    if ($len <= 7) {
        return substr($clean, 0, 2) . str_repeat('*', $len - 4) . substr($clean, -2);
    }
    return substr($clean, 0, 4) . str_repeat('*', max(4, $len - 7)) . substr($clean, -3);
}

// Compute summary statistics & infographic percentages
$totalCalls   = count($allUserCalls);
$spoofedCalls = array_values(array_filter($allUserCalls, fn($c) => !empty($c['is_spoofed'])));
$normalCalls  = array_values(array_filter($allUserCalls, fn($c) => empty($c['is_spoofed'])));

$spoofCount   = count($spoofedCalls);
$normalCount  = count($normalCalls);
$spoofPct     = $totalCalls > 0 ? round(($spoofCount / $totalCalls) * 100, 1) : 0.0;
$normalPct    = $totalCalls > 0 ? round(($normalCount / $totalCalls) * 100, 1) : 0.0;
$threatRate   = $spoofPct;

if ($spoofPct >= 25.0) {
    $overallRisk = 'CRITICAL';
    $riskColor   = 'text-red-400';
} elseif ($spoofCount > 0) {
    $overallRisk = 'HIGH';
    $riskColor   = 'text-amber-400';
} else {
    $overallRisk = 'LOW';
    $riskColor   = 'text-emerald-400';
}

// Generate deterministic batch SHA-256 report digest over all user call hashes
$hashConcat   = implode('|', array_map(fn($c) => $c['audio_hash'] ?? '', $allUserCalls));
$reportDigest = hash('sha256', $selectedEmail . '|' . $totalCalls . '|' . $hashConcat);
$reportId     = 'RPT-' . strtoupper(substr(hash('sha256', $selectedEmail), 0, 8));
$generatedAt  = date('Y-m-d H:i:s');

include 'templates/header.php';
?>
<style>
    .report-hero {
        background: linear-gradient(135deg, rgba(99, 102, 241, 0.14), rgba(14, 165, 233, 0.08) 55%, rgba(16, 185, 129, 0.08));
    }

    @media print {
        * {
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }
        body {
            background: #ffffff !important;
            color: #0f172a !important;
            font-size: 11pt;
        }
        aside,
        .no-print,
        script {
            display: none !important;
        }
        main {
            margin-left: 0 !important;
            width: 100% !important;
            min-height: auto !important;
        }
        header.report-header {
            position: static !important;
            background: #f8fafc !important;
            border-bottom: 2px solid #4f46e5 !important;
            padding: 16px 20px !important;
        }
        header.report-header h2 {
            color: #0f172a !important;
        }
        header.report-header p {
            color: #475569 !important;
        }
        .report-container {
            padding: 14px 20px !important;
            max-width: 100% !important;
        }
        .print-card {
            background: #ffffff !important;
            border: 1px solid #cbd5e1 !important;
            color: #0f172a !important;
            box-shadow: none !important;
            break-inside: avoid;
        }
        .print-card h3,
        .print-card .text-slate-100,
        .print-card .text-slate-200 {
            color: #0f172a !important;
        }
        .print-card .text-slate-300,
        .print-card .text-slate-400 {
            color: #334155 !important;
        }
        table {
            page-break-inside: auto;
        }
        tr {
            page-break-inside: avoid;
            page-break-after: auto;
        }
        thead {
            display: table-header-group;
        }
    }
</style>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="report-header bg-[#0d111c]/90 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div class="flex items-center gap-3">
                    <div class="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center text-white shadow-lg shadow-indigo-500/20">
                        <i class="fa-solid fa-file-shield text-base"></i>
                    </div>
                    <div>
                        <div class="flex items-center gap-2.5">
                            <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">User Summary Forensic Report</h2>
                            <span class="px-2.5 py-0.5 text-xs font-mono font-semibold rounded-md bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                                #<?= htmlspecialchars($reportId) ?>
                            </span>
                        </div>
                        <p class="text-xs text-slate-400 font-mono mt-0.5">
                            Subject: <span class="text-cyan-300"><?= htmlspecialchars($selectedEmail) ?></span> • Generated <?= htmlspecialchars($generatedAt) ?>
                        </p>
                    </div>
                </div>
                <div class="flex items-center gap-3 no-print">
                    <button type="button" onclick="window.print()"
                       class="px-4 py-2 bg-gradient-to-r from-indigo-600 to-cyan-600 text-white rounded-xl text-sm font-semibold hover:opacity-95 transition flex items-center gap-2 shadow-lg shadow-indigo-600/20 cursor-pointer">
                        <i class="fa-solid fa-print"></i>Print / Save PDF
                    </button>
                </div>
            </header>

            <div class="report-container p-6 space-y-5 max-w-6xl">
                <!-- Authorized User Selector -->
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4 no-print">
                    <div>
                        <label class="text-xs text-cyan-400 font-mono uppercase tracking-wider font-semibold">
                            <i class="fa-solid fa-user-check mr-1.5"></i>Authorized User Subject
                        </label>
                        <p class="text-[11px] text-slate-400 font-mono mt-0.5">Includes spoofed threats and privacy-masked normal call telemetry</p>
                    </div>
                    <?php if (!empty($acceptedEmails)): ?>
                        <select onchange="location.href='report.php?user_email=' + encodeURIComponent(this.value)"
                                class="bg-[#0d111c] border border-slate-700 rounded-xl px-4 py-2.5 text-slate-200 font-mono text-sm focus:outline-none focus:border-cyan-500 min-w-[260px]">
                            <?php foreach ($acceptedEmails as $email): ?>
                                <option value="<?= htmlspecialchars($email) ?>" <?= strcasecmp($email, $selectedEmail) === 0 ? 'selected' : '' ?>>
                                    <?= htmlspecialchars($email) ?>
                                </option>
                            <?php endforeach; ?>
                        </select>
                    <?php else: ?>
                        <span class="text-xs font-mono text-amber-400">No accepted users yet</span>
                    <?php endif; ?>
                </div>

                <?php if (!$isAuthorized): ?>
                    <div class="bg-[#111625] rounded-xl border border-amber-500/30 p-8 text-center print-card">
                        <i class="fa-solid fa-lock text-3xl text-amber-400 mb-3"></i>
                        <h3 class="text-base font-bold text-slate-100">Authorization Required</h3>
                        <p class="text-xs text-slate-400 font-mono mt-1">Accept this user's request in Permissions before generating their forensic summary report.</p>
                    </div>
                <?php else: ?>

                    <!-- Executive Summary KPI Cards -->
                    <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
                        <div class="bg-[#111625] rounded-xl p-5 border border-cyan-500/30 print-card">
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-cyan-400 font-mono uppercase font-semibold">Total Calls</p>
                                <span class="w-7 h-7 rounded-lg bg-cyan-500/15 text-cyan-400 flex items-center justify-center text-xs">
                                    <i class="fa-solid fa-phone-volume"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-bold text-slate-100 font-mono mt-2"><?= $totalCalls ?></p>
                            <p class="text-[11px] text-slate-400 font-mono mt-1">All logged interactions</p>
                        </div>

                        <div class="bg-[#111625] rounded-xl p-5 border border-rose-500/30 print-card">
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-rose-400 font-mono uppercase font-semibold">Spoofed / Spam</p>
                                <span class="w-7 h-7 rounded-lg bg-rose-500/15 text-rose-400 flex items-center justify-center text-xs">
                                    <i class="fa-solid fa-triangle-exclamation"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-bold text-rose-400 font-mono mt-2"><?= $spoofCount ?></p>
                            <p class="text-[11px] text-rose-300/80 font-mono mt-1"><?= $spoofPct ?>% of call volume</p>
                        </div>

                        <div class="bg-[#111625] rounded-xl p-5 border border-emerald-500/30 print-card">
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-emerald-400 font-mono uppercase font-semibold">Normal (Redacted)</p>
                                <span class="w-7 h-7 rounded-lg bg-emerald-500/15 text-emerald-400 flex items-center justify-center text-xs">
                                    <i class="fa-solid fa-user-lock"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-bold text-emerald-400 font-mono mt-2"><?= $normalCount ?></p>
                            <p class="text-[11px] text-emerald-300/80 font-mono mt-1"><?= $normalPct ?>% privacy-masked</p>
                        </div>

                        <div class="bg-[#111625] rounded-xl p-5 border border-amber-500/30 print-card">
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-amber-400 font-mono uppercase font-semibold">Exposure Risk</p>
                                <span class="w-7 h-7 rounded-lg bg-amber-500/15 text-amber-400 flex items-center justify-center text-xs">
                                    <i class="fa-solid fa-gauge-high"></i>
                                </span>
                            </div>
                            <p class="text-2xl font-bold <?= $riskColor ?> font-mono mt-2">
                                <?= $overallRisk ?> <span class="text-base">(<?= $threatRate ?>%)</span>
                            </p>
                            <p class="text-[11px] text-slate-400 font-mono mt-1">Based on spoof ratio</p>
                        </div>
                    </div>

                    <!-- Infographic Visual Breakdown -->
                    <div class="report-hero bg-[#111625] rounded-xl border border-indigo-500/30 p-5 print-card">
                        <div class="flex flex-col md:flex-row md:items-center justify-between gap-2 mb-4">
                            <div>
                                <h3 class="text-sm font-bold text-slate-100 font-sans flex items-center gap-2">
                                    <i class="fa-solid fa-chart-simple text-cyan-400"></i>
                                    Call Classification & Threat Exposure Infographic
                                </h3>
                                <p class="text-xs text-slate-400 font-mono mt-0.5">Visual proportion of flagged vishing/spam events vs. privacy-protected normal calls</p>
                            </div>
                            <div class="flex items-center gap-4 text-xs font-mono">
                                <span class="flex items-center gap-1.5 text-rose-300">
                                    <span class="w-3 h-3 rounded-sm bg-rose-500 inline-block"></span>
                                    Spoofed (<?= $spoofPct ?>%)
                                </span>
                                <span class="flex items-center gap-1.5 text-emerald-300">
                                    <span class="w-3 h-3 rounded-sm bg-emerald-500 inline-block"></span>
                                    Normal (<?= $normalPct ?>%)
                                </span>
                            </div>
                        </div>

                        <!-- Stacked Distribution Bar -->
                        <div class="w-full h-5 rounded-full bg-slate-800/90 overflow-hidden flex border border-slate-700/70">
                            <?php if ($totalCalls > 0): ?>
                                <?php if ($spoofPct > 0): ?>
                                    <div class="h-full bg-gradient-to-r from-rose-600 to-amber-500 flex items-center justify-center text-[10px] font-mono font-bold text-white"
                                         style="width: <?= max(6, $spoofPct) ?>%;">
                                        <?= $spoofPct ?>%
                                    </div>
                                <?php endif; ?>
                                <?php if ($normalPct > 0): ?>
                                    <div class="h-full bg-gradient-to-r from-emerald-500 to-teal-400 flex items-center justify-center text-[10px] font-mono font-bold text-slate-950"
                                         style="width: <?= max(6, $normalPct) ?>%;">
                                        <?= $normalPct ?>%
                                    </div>
                                <?php endif; ?>
                            <?php else: ?>
                                <div class="h-full bg-slate-700 w-full flex items-center justify-center text-[10px] font-mono text-slate-300">
                                    No Call Telemetry Available
                                </div>
                            <?php endif; ?>
                        </div>

                        <!-- Legend Metric Strip -->
                        <div class="grid grid-cols-1 md:grid-cols-3 gap-3 mt-4 text-xs font-mono">
                            <div class="bg-[#0d111c]/80 border border-slate-800 rounded-lg p-3 flex items-center justify-between">
                                <span class="text-slate-400"><i class="fa-solid fa-shield-virus text-rose-400 mr-1.5"></i>Threat Density</span>
                                <span class="text-rose-300 font-bold"><?= $spoofCount ?> / <?= $totalCalls ?> Calls</span>
                            </div>
                            <div class="bg-[#0d111c]/80 border border-slate-800 rounded-lg p-3 flex items-center justify-between">
                                <span class="text-slate-400"><i class="fa-solid fa-eye-slash text-cyan-400 mr-1.5"></i>Redacted Contacts</span>
                                <span class="text-cyan-300 font-bold"><?= $normalCount ?> Masked</span>
                            </div>
                            <div class="bg-[#0d111c]/80 border border-slate-800 rounded-lg p-3 flex items-center justify-between">
                                <span class="text-slate-400"><i class="fa-solid fa-scale-balanced text-amber-400 mr-1.5"></i>Compliance Mode</span>
                                <span class="text-amber-300 font-bold">PDPA / ACPO Safe</span>
                            </div>
                        </div>
                    </div>

                    <!-- Third-Party Privacy Compliance Notice -->
                    <div class="bg-gradient-to-r from-indigo-500/15 via-cyan-500/10 to-teal-500/10 border border-cyan-500/30 rounded-xl p-4 flex items-start gap-3 print-card">
                        <div class="w-8 h-8 rounded-lg bg-cyan-500/20 text-cyan-300 flex items-center justify-center flex-shrink-0 mt-0.5">
                            <i class="fa-solid fa-user-shield text-sm"></i>
                        </div>
                        <div class="text-xs text-slate-300 leading-relaxed">
                            <strong class="text-cyan-300">Third-Party Privacy Safeguard (Data Minimization):</strong>
                            All call interactions for <strong class="text-white"><?= htmlspecialchars($selectedEmail) ?></strong> are accounted for in this summary.
                            Flagged spoofed/spam calls retain full forensic identifiers for investigation, whereas legitimate/normal contacts are
                            <strong class="text-emerald-300">masked and stripped of personal identifiers</strong> to prevent unauthorized third-party data exposure.
                        </div>
                    </div>

                    <!-- Combined Call & Contact Summary Table -->
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden print-card">
                        <div class="px-6 py-4 border-b border-slate-800 bg-gradient-to-r from-[#131a2e] to-[#111625] flex items-center justify-between">
                            <div>
                                <h3 class="text-sm font-bold text-slate-100 font-sans flex items-center gap-2">
                                    <i class="fa-solid fa-address-book text-indigo-400"></i>
                                    Consolidated Contact & Call Activity Summary
                                </h3>
                                <p class="text-xs text-slate-400 font-mono mt-0.5">Showing all <?= $totalCalls ?> recorded call events (Spoofed + Privacy-Masked Normal)</p>
                            </div>
                            <span class="px-3 py-1 rounded-full text-[11px] font-mono bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                                <?= $totalCalls ?> Records
                            </span>
                        </div>

                        <?php if (empty($allUserCalls)): ?>
                            <div class="p-8 text-center text-xs text-slate-400 font-mono">
                                No call records found for <?= htmlspecialchars($selectedEmail) ?>.
                            </div>
                        <?php else: ?>
                            <div class="overflow-x-auto">
                                <table class="w-full text-left">
                                    <thead class="bg-[#0d111c] border-b border-slate-800">
                                        <tr class="text-[11px] uppercase tracking-wider text-slate-400 font-mono">
                                            <th class="py-3 px-5">Ref ID</th>
                                            <th class="py-3 px-5">Date / Time</th>
                                            <th class="py-3 px-5">Contact Identifier</th>
                                            <th class="py-3 px-5">Classification</th>
                                            <th class="py-3 px-5">Risk</th>
                                            <th class="py-3 px-5">Forensic Note / Privacy Status</th>
                                        </tr>
                                    </thead>
                                    <tbody class="divide-y divide-slate-800/60 text-xs">
                                        <?php foreach ($allUserCalls as $call): 
                                            $isSpoof = !empty($call['is_spoofed']);
                                            $displayPhone = $isSpoof
                                                ? ($call['phone'] ?? 'Unknown')
                                                : maskThirdPartyNumber($call['phone'] ?? 'Unknown');
                                        ?>
                                        <tr class="<?= $isSpoof ? 'bg-rose-500/5 hover:bg-rose-500/10' : 'hover:bg-slate-800/30' ?> transition">
                                            <td class="py-3.5 px-5 font-mono text-indigo-400 font-semibold">
                                                #<?= htmlspecialchars($call['case_id']) ?>
                                            </td>
                                            <td class="py-3.5 px-5 font-mono text-slate-400">
                                                <?= htmlspecialchars($call['timestamp']) ?>
                                            </td>
                                            <td class="py-3.5 px-5 font-mono <?= $isSpoof ? 'text-slate-100 font-semibold' : 'text-slate-400' ?>">
                                                <?= htmlspecialchars($displayPhone) ?>
                                                <?php if (!$isSpoof): ?>
                                                    <span class="ml-1.5 px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-cyan-300 border border-slate-700/80">Masked</span>
                                                <?php endif; ?>
                                            </td>
                                            <td class="py-3.5 px-5">
                                                <?php if ($isSpoof): ?>
                                                    <span class="px-2.5 py-1 rounded-md font-mono font-semibold bg-rose-500/15 text-rose-400 border border-rose-500/30">
                                                        <i class="fa-solid fa-circle-exclamation mr-1"></i>SPOOF / SPAM
                                                    </span>
                                                <?php else: ?>
                                                    <span class="px-2.5 py-1 rounded-md font-mono font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                                                        <i class="fa-solid fa-check mr-1"></i>NORMAL
                                                    </span>
                                                <?php endif; ?>
                                            </td>
                                            <td class="py-3.5 px-5 font-mono font-bold <?= $isSpoof ? 'text-rose-400' : 'text-emerald-400' ?>">
                                                <?= htmlspecialchars((string)$call['risk']) ?>%
                                            </td>
                                            <td class="py-3.5 px-5 text-slate-400">
                                                <?php if ($isSpoof): ?>
                                                    <span class="text-rose-200"><?= htmlspecialchars($call['termination_reason'] ?? 'Flagged by Vishing Shield') ?></span>
                                                <?php else: ?>
                                                    <span class="italic text-slate-500">Authentic call — third-party details withheld for privacy</span>
                                                <?php endif; ?>
                                            </td>
                                        </tr>
                                        <?php endforeach; ?>
                                    </tbody>
                                </table>
                            </div>
                        <?php endif; ?>
                    </div>

                    <!-- Batch SHA-256 Integrity Digest -->
                    <div class="bg-[#111625] rounded-xl border border-emerald-500/25 p-5 print-card">
                        <h3 class="text-sm font-bold text-slate-100 mb-2 font-sans flex items-center gap-2">
                            <i class="fa-solid fa-fingerprint text-emerald-400"></i>Consolidated Report SHA-256 Digest
                        </h3>
                        <p class="text-[11px] text-slate-400 font-mono mb-3">
                            Cryptographic integrity seal covering all <?= $totalCalls ?> call telemetry entries for <span class="text-cyan-300"><?= htmlspecialchars($selectedEmail) ?></span>:
                        </p>
                        <div class="bg-[#0d111c] rounded-lg p-3 border border-emerald-500/20">
                            <p class="text-xs font-mono text-emerald-400 break-all"><?= htmlspecialchars($reportDigest) ?></p>
                        </div>
                    </div>

                <?php endif; ?>
            </div>
        </main>
    </div>
    <script src="alert_toast.js"></script>
</body>
<?php include 'templates/footer.php'; ?>