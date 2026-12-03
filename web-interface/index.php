<?php
// index.php - Investigator Dashboard (Primary Entry Point)
if (session_status() === PHP_SESSION_NONE) {
    session_start();
}
$page_title = 'Investigator Dashboard - Vishing Shield';
require_once 'config.php';

if (file_exists('data/cases.php')) {
    require_once 'data/cases.php';
}

checkInvestigatorAuth();

$notification = "";
$notification_type = "success";

// Track deleted case IDs/emails in session so deleted items stay removed in UI
if (!isset($_SESSION['deleted_cases'])) {
    $_SESSION['deleted_cases'] = [];
}

// ============================================================
// 1. FETCH LIVE DATA
// ============================================================
$accessRequests = function_exists('getAccessRequests') ? getAccessRequests() : [];

if (empty($accessRequests)) {
    if (!isset($_SESSION['access_requests_fallback'])) {
        $_SESSION['access_requests_fallback'] = [
            ['doc_id' => 'req-001', 'id' => 'REQ-9012', 'userEmail' => 'user.alpha@victim-org.com',   'requestedAt' => '2026-10-02 10:30:00', 'status' => 'pending',  'totalCalls' => 12, 'spoofedCalls' => 3, 'realCalls' => 9],
        ];
    }
    $accessRequests = $_SESSION['access_requests_fallback'];
}

// ============================================================
// 2. HANDLE POST ACCEPT / REJECT / DELETE CASE ACTIONS
// ============================================================
if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_POST['action'])) {
    $action = trim($_POST['action']);

    if ($action === 'delete_case' && isset($_POST['target_key'])) {
        $targetKey = trim($_POST['target_key']);
        $targetEmail = strtolower(trim($_POST['target_email'] ?? ''));

        if ($targetKey !== '') {
            $_SESSION['deleted_cases'][$targetKey] = true;
        }
        if ($targetEmail !== '') {
            $_SESSION['deleted_cases']['email:' . $targetEmail] = true;
        }

        // Also update session fallback if present
        if (!empty($_SESSION['access_requests_fallback'])) {
            $_SESSION['access_requests_fallback'] = array_values(array_filter(
                $_SESSION['access_requests_fallback'],
                function ($r) use ($targetKey, $targetEmail) {
                    $idMatch = (($r['doc_id'] ?? '') === $targetKey) || (($r['id'] ?? '') === $targetKey);
                    $emailMatch = ($targetEmail !== '' && strtolower(trim($r['userEmail'] ?? '')) === $targetEmail);
                    return !($idMatch || $emailMatch);
                }
            ));
        }

        // Attempt optional helper if defined in config.php
        if (function_exists('deleteAccessRequest')) {
            deleteAccessRequest($targetKey);
        } elseif (function_exists('updateAccessRequestStatus')) {
            updateAccessRequestStatus($targetKey, 'revoked');
        }

        $notification = "🗑️ Authorized case removed from active dashboard.";
        $notification_type = "warning";
    } elseif (isset($_POST['doc_id']) && ($action === 'accept' || $action === 'reject')) {
        $docId     = trim($_POST['doc_id']);
        $newStatus = ($action === 'accept') ? 'accepted' : 'rejected';

        $success = function_exists('updateAccessRequestStatus') 
            ? updateAccessRequestStatus($docId, $newStatus) 
            : false;

        foreach ($accessRequests as &$req) {
            if (($req['doc_id'] ?? '') === $docId || ($req['id'] ?? '') === $docId) {
                $req['status'] = $newStatus;
                $reqKey = $req['doc_id'] ?? $req['id'] ?? '';
                $reqEmail = strtolower(trim($req['userEmail'] ?? ''));
                unset($_SESSION['deleted_cases'][$reqKey]);
                if ($reqEmail !== '') {
                    unset($_SESSION['deleted_cases']['email:' . $reqEmail]);
                }
                break;
            }
        }
        unset($req);
        $_SESSION['access_requests_fallback'] = $accessRequests;

        $notification = $success
            ? "✅ Access request updated to " . strtoupper($newStatus) . " in Firestore database."
            : "⚠️ Decision updated to " . strtoupper($newStatus) . " locally.";

        $notification_type = $success ? "success" : "warning";
    }
}

// Filter out cases deleted during this session
$accessRequests = array_values(array_filter($accessRequests, function ($r) {
    $key = $r['doc_id'] ?? ($r['id'] ?? '');
    $email = strtolower(trim($r['userEmail'] ?? ''));
    if ($key !== '' && !empty($_SESSION['deleted_cases'][$key])) {
        return false;
    }
    if ($email !== '' && !empty($_SESSION['deleted_cases']['email:' . $email])) {
        return false;
    }
    return true;
}));

// Fetch all Firestore logs and compute accurate per-user counts
$allLogs = fetchAllFirestoreCallLogs();
foreach ($accessRequests as &$req) {
    $email = strtolower(trim($req['userEmail'] ?? ''));
    if ($email !== '' && $email !== 'unknown user') {
        $matchingLogs = array_values(array_filter(
            $allLogs,
            fn($l) => strtolower(trim($l['userEmail'] ?? '')) === $email
        ));
        $req['totalCalls']   = count($matchingLogs);
        $req['spoofedCalls'] = count(array_filter($matchingLogs, fn($l) => !empty($l['is_spoofed'])));
        $req['realCalls']    = $req['totalCalls'] - $req['spoofedCalls'];
    } else {
        $req['totalCalls']   = (int)($req['totalCalls'] ?? 0);
        $req['spoofedCalls'] = (int)($req['spoofedCalls'] ?? 0);
        $req['realCalls']    = max(0, $req['totalCalls'] - $req['spoofedCalls']);
    }
}
unset($req);

// ============================================================
// 3. CATEGORIZE STATUSES & GLOBAL TELEMETRY
// ============================================================
$pendingRequests  = array_values(array_filter($accessRequests, fn($r) => strtolower($r['status'] ?? '') === 'pending'));
$acceptedCases    = array_values(array_filter($accessRequests, fn($r) => strtolower($r['status'] ?? '') === 'accepted'));
$rejectedRequests = array_values(array_filter($accessRequests, fn($r) => strtolower($r['status'] ?? '') === 'rejected'));

$authorizedCalls  = getForensicCalls('Default Case', false);
$authorizedSpoof  = array_values(array_filter($authorizedCalls, fn($c) => !empty($c['is_spoofed'])));

$selectedUserEmail = $_GET['user_email'] ?? null;
$activeTab         = $_GET['tab'] ?? 'calls';
$selectedUser      = null;

if ($selectedUserEmail) {
    foreach ($acceptedCases as $case) {
        if (strcasecmp($case['userEmail'] ?? '', $selectedUserEmail) === 0) {
            $selectedUser = $case;
            break;
        }
    }
}

$selectedUserSpoofedCalls = $selectedUser ? getForensicCalls($selectedUser['userEmail'], true) : [];
$pending_notifications = $pendingRequests;

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <!-- HEADER -->
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">
                        <?php if ($selectedUser): ?>
                            🔬 Case Workspace: <?= htmlspecialchars($selectedUser['userEmail']) ?>
                        <?php else: ?>
                            🛡 Digital Forensics Command Center
                        <?php endif; ?>
                    </h2>
                    <p class="text-xs text-slate-400 font-mono">
                        <?php if ($selectedUser): ?>
                            Active Forensic Investigation • Authorized Spoofed Call Stream
                        <?php else: ?>
                            Real-time Voice Fraud Analysis & Access Control
                        <?php endif; ?>
                    </p>
                </div>
                <div class="flex items-center gap-3">
                    <span class="px-3 py-1.5 text-xs font-mono font-semibold rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">
                        <i class="fa-solid fa-circle text-[8px] mr-2 animate-pulse"></i>ONLINE
                    </span>
                    <?php if ($selectedUser): ?>
                        <a href="index.php" class="px-4 py-2 bg-slate-800/60 text-slate-300 border border-slate-700 rounded-xl text-xs font-semibold hover:bg-slate-700 transition">
                            <i class="fa-solid fa-arrow-left mr-1"></i>Back to Overview
                        </a>
                    <?php else: ?>
                        <a href="calls.php" class="px-3.5 py-2 bg-indigo-600/20 text-indigo-300 border border-indigo-500/30 rounded-xl text-xs font-mono font-semibold hover:bg-indigo-600/30 transition">
                            <i class="fa-solid fa-phone mr-1.5"></i>All Call Logs
                        </a>
                    <?php endif; ?>
                </div>
            </header>

            <div class="p-6 space-y-6 max-w-7xl">

                <!-- NOTIFICATION BANNER -->
                <?php if ($notification): ?>
                <div class="p-4 rounded-xl border <?= $notification_type === 'success' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-amber-500/10 border-amber-500/30 text-amber-400'; ?>">
                    <i class="fa-solid fa-<?= $notification_type === 'success' ? 'check-circle' : 'exclamation-circle'; ?> mr-2"></i>
                    <?= htmlspecialchars($notification) ?>
                </div>
                <?php endif; ?>

                <?php if ($selectedUser): ?>
                    <!-- CASE WORKSPACE VIEW -->
                    <div class="grid grid-cols-4 gap-4">
                        <div class="bg-gradient-to-br from-cyan-500/15 via-[#111625] to-[#111625] rounded-xl p-5 border border-cyan-400/50 shadow-lg shadow-cyan-950/30">
                            <p class="text-xs text-cyan-300 font-mono uppercase font-semibold">Total Calls</p>
                            <p class="text-3xl font-bold text-white font-mono mt-2"><?= $selectedUser['totalCalls'] ?></p>
                        </div>
                        <div class="bg-gradient-to-br from-rose-500/15 via-[#111625] to-[#111625] rounded-xl p-5 border border-rose-400/50 shadow-lg shadow-rose-950/30">
                            <p class="text-xs text-rose-300 font-mono uppercase font-semibold">Spoofed / Spam</p>
                            <p class="text-3xl font-bold text-rose-400 font-mono mt-2"><?= count($selectedUserSpoofedCalls) ?></p>
                        </div>
                        <div class="bg-gradient-to-br from-emerald-500/15 via-[#111625] to-[#111625] rounded-xl p-5 border border-emerald-400/50 shadow-lg shadow-emerald-950/30">
                            <p class="text-xs text-emerald-300 font-mono uppercase font-semibold">Authentic</p>
                            <p class="text-3xl font-bold text-emerald-400 font-mono mt-2"><?= $selectedUser['realCalls'] ?></p>
                        </div>
                        <div class="bg-gradient-to-br from-amber-500/15 via-[#111625] to-[#111625] rounded-xl p-5 border border-amber-400/50 shadow-lg shadow-amber-950/30">
                            <p class="text-xs text-amber-300 font-mono uppercase font-semibold">Threat Score</p>
                            <p class="text-3xl font-bold text-amber-400 font-mono mt-2">
                                <?= round((count($selectedUserSpoofedCalls) / max(1, $selectedUser['totalCalls'])) * 100, 1) ?>%
                            </p>
                        </div>
                    </div>

                    <!-- Tabs -->
                    <div class="flex gap-3 border-b border-slate-800/60 pb-3">
                        <a href="?user_email=<?= urlencode($selectedUser['userEmail']) ?>&tab=calls"
                           class="px-5 py-2.5 rounded-lg text-sm font-bold transition <?= $activeTab === 'calls' ? 'bg-indigo-600 text-white' : 'bg-[#111625] text-slate-400 hover:bg-slate-800'; ?>">
                            📞 Spoofed Call Logs (<?= count($selectedUserSpoofedCalls) ?>)
                        </a>
                        <a href="?user_email=<?= urlencode($selectedUser['userEmail']) ?>&tab=telemetry"
                           class="px-5 py-2.5 rounded-lg text-sm font-bold transition <?= $activeTab === 'telemetry' ? 'bg-indigo-600 text-white' : 'bg-[#111625] text-slate-400 hover:bg-slate-800'; ?>">
                            📊 Telemetry
                        </a>
                        <a href="report.php?user_email=<?= urlencode($selectedUser['userEmail']) ?>"
                           class="px-5 py-2.5 rounded-lg text-sm font-bold transition bg-[#111625] text-slate-400 hover:bg-slate-800">
                            📄 Summary Report
                        </a>
                    </div>

                    <?php if ($activeTab === 'calls'): ?>
                        <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                            <div class="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
                                <h3 class="text-base font-bold text-slate-100 font-sans">Intercepted Spam / Spoofed Calls</h3>
                                <a href="calls.php?user_email=<?= urlencode($selectedUser['userEmail']) ?>" class="text-xs font-mono text-indigo-400 hover:text-indigo-300">Open Full Call View →</a>
                            </div>
                            <?php if (empty($selectedUserSpoofedCalls)): ?>
                                <div class="p-10 text-center text-slate-400 text-sm font-mono">
                                    No spoofed or spam calls logged for this user yet.
                                </div>
                            <?php else: ?>
                                <div class="overflow-x-auto">
                                    <table class="w-full text-left">
                                        <thead class="bg-[#0d111c] border-b border-slate-800">
                                            <tr class="text-[11px] uppercase tracking-wider text-slate-400 font-mono">
                                                <th class="py-3 px-6">Case ID</th>
                                                <th class="py-3 px-6">Timestamp</th>
                                                <th class="py-3 px-6">Caller Number</th>
                                                <th class="py-3 px-6">Risk</th>
                                                <th class="py-3 px-6">Detection Reason</th>
                                                <th class="py-3 px-6 text-right">Actions</th>
                                            </tr>
                                        </thead>
                                        <tbody class="divide-y divide-slate-800/60">
                                            <?php foreach ($selectedUserSpoofedCalls as $call): ?>
                                            <tr class="hover:bg-slate-800/30 transition">
                                                <td class="py-4 px-6 font-mono text-xs text-indigo-400 font-bold">#<?= htmlspecialchars($call['case_id']) ?></td>
                                                <td class="py-4 px-6 font-mono text-xs text-slate-400"><?= htmlspecialchars($call['timestamp']) ?></td>
                                                <td class="py-4 px-6 font-mono text-sm text-slate-200"><?= htmlspecialchars($call['phone']) ?></td>
                                                <td class="py-4 px-6 font-mono text-sm font-bold text-red-400"><?= $call['risk'] ?>%</td>
                                                <td class="py-4 px-6 text-xs text-slate-300"><?= htmlspecialchars($call['termination_reason']) ?></td>
                                                <td class="py-4 px-6 text-right">
                                                    <a href="report.php?user_email=<?= urlencode($selectedUser['userEmail']) ?>"
                                                       class="px-3 py-1.5 rounded-lg text-xs font-mono text-indigo-400 bg-indigo-950/40 border border-indigo-800/50 hover:bg-indigo-900/50 transition">
                                                        Summary Report
                                                    </a>
                                                </td>
                                            </tr>
                                            <?php endforeach; ?>
                                        </tbody>
                                    </table>
                                </div>
                            <?php endif; ?>
                        </div>

                    <?php elseif ($activeTab === 'telemetry'): ?>
                        <div class="grid grid-cols-2 gap-6">
                            <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-6">
                                <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans">Call Breakdown</h3>
                                <div style="height: 240px;"><canvas id="callsChart"></canvas></div>
                            </div>
                            <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-6">
                                <h3 class="text-sm font-bold text-slate-100 mb-4 font-sans">Case Details</h3>
                                <ul class="space-y-3 text-sm">
                                    <li class="flex justify-between py-2 border-b border-slate-800/40">
                                        <span class="text-slate-400">Total Intercepted</span>
                                        <strong class="text-slate-200 font-mono"><?= $selectedUser['totalCalls'] ?></strong>
                                    </li>
                                    <li class="flex justify-between py-2 border-b border-slate-800/40">
                                        <span class="text-slate-400">Spoofed / Vishing</span>
                                        <strong class="text-red-400 font-mono"><?= count($selectedUserSpoofedCalls) ?></strong>
                                    </li>
                                    <li class="flex justify-between py-2">
                                        <span class="text-slate-400">Authentic Voice</span>
                                        <strong class="text-emerald-400 font-mono"><?= $selectedUser['realCalls'] ?></strong>
                                    </li>
                                </ul>
                            </div>
                        </div>
                        <script>
                            new Chart(document.getElementById('callsChart').getContext('2d'), {
                                type: 'doughnut',
                                data: {
                                    labels: ['Spoofed', 'Authentic'],
                                    datasets: [{
                                        data: [<?= count($selectedUserSpoofedCalls) ?>, <?= $selectedUser['realCalls'] ?>],
                                        backgroundColor: ['#ef4444', '#10b981'],
                                        borderColor: '#111625',
                                        borderWidth: 3
                                    }]
                                },
                                options: { responsive: true, maintainAspectRatio: false }
                            });
                        </script>
                    <?php endif; ?>

                <?php else: ?>
                    <!-- OVERVIEW HUB -->

                    <!-- Highlighted Top Command KPI Strip -->
                    <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                        <div class="relative overflow-hidden bg-gradient-to-br from-cyan-500/20 via-[#121a2e] to-[#0f1524] rounded-2xl p-5 border border-cyan-400/50 shadow-lg shadow-cyan-950/40 ring-1 ring-cyan-400/20">
                            <div class="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-cyan-400 to-sky-500"></div>
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-cyan-300 font-mono uppercase font-bold tracking-wider">Authorized Calls</p>
                                <span class="w-9 h-9 rounded-xl bg-cyan-500/20 border border-cyan-400/30 text-cyan-300 flex items-center justify-center text-sm">
                                    <i class="fa-solid fa-phone-volume"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-extrabold text-white font-mono mt-3"><?= count($authorizedCalls) ?></p>
                            <p class="text-[11px] text-cyan-200/75 font-mono mt-1.5">Across <?= count($acceptedCases) ?> accepted users</p>
                        </div>

                        <div class="relative overflow-hidden bg-gradient-to-br from-rose-500/20 via-[#1c1322] to-[#0f1524] rounded-2xl p-5 border border-rose-400/50 shadow-lg shadow-rose-950/40 ring-1 ring-rose-400/20">
                            <div class="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-rose-500 to-amber-500"></div>
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-rose-300 font-mono uppercase font-bold tracking-wider">Spoofed / Spam Alerts</p>
                                <span class="w-9 h-9 rounded-xl bg-rose-500/20 border border-rose-400/30 text-rose-300 flex items-center justify-center text-sm">
                                    <i class="fa-solid fa-triangle-exclamation"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-extrabold text-rose-300 font-mono mt-3"><?= count($authorizedSpoof) ?></p>
                            <p class="text-[11px] text-rose-200/75 font-mono mt-1.5">Flagged high-risk calls</p>
                        </div>

                        <div class="relative overflow-hidden bg-gradient-to-br from-emerald-500/20 via-[#102222] to-[#0f1524] rounded-2xl p-5 border border-emerald-400/50 shadow-lg shadow-emerald-950/40 ring-1 ring-emerald-400/20">
                            <div class="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-emerald-400 to-teal-500"></div>
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-emerald-300 font-mono uppercase font-bold tracking-wider">Authorized Cases</p>
                                <span class="w-9 h-9 rounded-xl bg-emerald-500/20 border border-emerald-400/30 text-emerald-300 flex items-center justify-center text-sm">
                                    <i class="fa-solid fa-user-shield"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-extrabold text-emerald-300 font-mono mt-3"><?= count($acceptedCases) ?></p>
                            <p class="text-[11px] text-emerald-200/75 font-mono mt-1.5">Approved for review</p>
                        </div>

                        <div class="relative overflow-hidden bg-gradient-to-br from-amber-500/20 via-[#221b11] to-[#0f1524] rounded-2xl p-5 border border-amber-400/50 shadow-lg shadow-amber-950/40 ring-1 ring-amber-400/20">
                            <div class="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-amber-400 to-orange-500"></div>
                            <div class="flex items-center justify-between">
                                <p class="text-xs text-amber-300 font-mono uppercase font-bold tracking-wider">Pending Approvals</p>
                                <span class="w-9 h-9 rounded-xl bg-amber-500/20 border border-amber-400/30 text-amber-300 flex items-center justify-center text-sm">
                                    <i class="fa-solid fa-clock"></i>
                                </span>
                            </div>
                            <p class="text-3xl font-extrabold text-amber-300 font-mono mt-3"><?= count($pendingRequests) ?></p>
                            <p class="text-[11px] text-amber-200/75 font-mono mt-1.5">Awaiting investigator action</p>
                        </div>
                    </div>

                    <!-- Pending Access Requests Section -->
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                        <div class="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
                            <div>
                                <h3 class="text-base font-bold text-slate-100 font-sans flex items-center gap-2">
                                    <i class="fa-solid fa-bell text-amber-400"></i>
                                    Pending Access Requests
                                </h3>
                                <p class="text-xs text-slate-400 font-mono">Approve app users requesting voice forensic review</p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono rounded-full bg-amber-500/20 text-amber-400 border border-amber-500/30">
                                <?= count($pendingRequests) ?> Pending
                            </span>
                        </div>

                        <?php if (empty($pendingRequests)): ?>
                            <div class="px-6 py-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-slate-400 font-mono">
                                <div class="flex items-center gap-2.5">
                                    <i class="fa-solid fa-circle-check text-emerald-400 text-sm"></i>
                                    <span>No pending access requests right now. All incoming user permissions are up to date.</span>
                                </div>
                                <a href="permissions.php" class="text-indigo-400 hover:text-indigo-300 font-semibold">Manage Permissions →</a>
                            </div>
                        <?php else: ?>
                            <div class="overflow-x-auto">
                                <table class="w-full text-left">
                                    <thead class="bg-[#0d111c] border-b border-slate-800">
                                        <tr class="text-[11px] uppercase tracking-wider text-slate-400 font-mono">
                                            <th class="py-3 px-6">User Mobile Email</th>
                                            <th class="py-3 px-6">Request ID</th>
                                            <th class="py-3 px-6">Timestamp</th>
                                            <th class="py-3 px-6">Status</th>
                                            <th class="py-3 px-6 text-right">Action</th>
                                        </tr>
                                    </thead>
                                    <tbody class="divide-y divide-slate-800/60">
                                        <?php foreach ($pendingRequests as $req): ?>
                                        <tr class="hover:bg-slate-800/30 transition">
                                            <td class="py-4 px-6">
                                                <strong class="text-slate-200 font-sans text-sm"><?= htmlspecialchars($req['userEmail'] ?? '') ?></strong>
                                            </td>
                                            <td class="py-4 px-6"><code class="text-xs font-mono text-indigo-400"><?= htmlspecialchars($req['id'] ?? $req['doc_id']) ?></code></td>
                                            <td class="py-4 px-6 text-xs text-slate-400 font-mono"><?= htmlspecialchars($req['requestedAt'] ?? '') ?></td>
                                            <td class="py-4 px-6">
                                                <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/30">
                                                    <?= strtoupper(htmlspecialchars($req['status'])) ?>
                                                </span>
                                            </td>
                                            <td class="py-4 px-6 text-right">
                                                <form method="POST" action="index.php" class="inline-flex gap-2">
                                                    <input type="hidden" name="doc_id" value="<?= htmlspecialchars($req['doc_id'] ?? $req['id']) ?>">
                                                    <button type="submit" name="action" value="accept"
                                                            onclick="return confirm('Accept this request?');"
                                                            class="px-4 py-2 bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 rounded-lg text-xs font-bold hover:bg-emerald-600/30 transition">
                                                        <i class="fa-solid fa-check mr-1"></i>Accept
                                                    </button>
                                                    <button type="submit" name="action" value="reject"
                                                            onclick="return confirm('Reject this request?');"
                                                            class="px-4 py-2 bg-red-600/20 text-red-400 border border-red-500/30 rounded-lg text-xs font-bold hover:bg-red-600/30 transition">
                                                        <i class="fa-solid fa-xmark mr-1"></i>Reject
                                                    </button>
                                                </form>
                                            </td>
                                        </tr>
                                        <?php endforeach; ?>
                                    </tbody>
                                </table>
                            </div>
                        <?php endif; ?>
                    </div>

                    <!-- Authorized Cases List -->
                    <?php if (!empty($acceptedCases)): ?>
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-6">
                        <h3 class="text-base font-bold text-slate-100 mb-4 font-sans flex items-center gap-2">
                            <i class="fa-solid fa-folder-open text-emerald-400"></i>
                            Authorized Cases (<?= count($acceptedCases) ?>)
                        </h3>
                        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
                            <?php foreach ($acceptedCases as $case): 
                                $caseKey = $case['doc_id'] ?? ($case['id'] ?? $case['userEmail']);
                            ?>
                            <div class="p-4 bg-[#0d111c] rounded-xl border border-slate-800 hover:border-emerald-500/30 transition flex items-center justify-between gap-3">
                                <a href="?user_email=<?= urlencode($case['userEmail']) ?>&tab=calls"
                                   class="flex items-center gap-3 flex-1 min-w-0 group">
                                    <div class="w-10 h-10 rounded-full bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center flex-shrink-0">
                                        <i class="fa-solid fa-user-shield text-emerald-400"></i>
                                    </div>
                                    <div class="flex-1 min-w-0">
                                        <p class="text-sm font-bold text-slate-200 group-hover:text-emerald-300 transition truncate">
                                            <?= htmlspecialchars($case['userEmail']) ?>
                                        </p>
                                        <p class="text-[10px] text-emerald-400 font-mono mt-0.5">
                                            Authorized • <?= (int)$case['spoofedCalls'] ?> Spoofed / <?= (int)$case['totalCalls'] ?> Total
                                        </p>
                                    </div>
                                </a>

                                <form method="POST" action="index.php" class="flex-shrink-0">
                                    <input type="hidden" name="action" value="delete_case">
                                    <input type="hidden" name="target_key" value="<?= htmlspecialchars($caseKey) ?>">
                                    <input type="hidden" name="target_email" value="<?= htmlspecialchars($case['userEmail'] ?? '') ?>">
                                    <button type="submit"
                                            onclick="return confirm('Delete authorized case for <?= htmlspecialchars(addslashes($case['userEmail'] ?? 'this user')) ?>?');"
                                            title="Delete Authorized Case"
                                            class="px-2.5 py-2 rounded-lg bg-rose-500/10 text-rose-400 border border-rose-500/30 hover:bg-rose-500/25 transition text-xs font-mono cursor-pointer">
                                        <i class="fa-solid fa-trash-can"></i>
                                    </button>
                                </form>
                            </div>
                            <?php endforeach; ?>
                        </div>
                    </div>
                    <?php endif; ?>

                <?php endif; ?>
            </div>
        </main>
    </div>
    <script src="alert_toast.js"></script>
    </body>

<?php include 'templates/footer.php'; ?>