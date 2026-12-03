<?php
// web-interface/permissions.php - Permission & Access Request Management
session_start();
$page_title = 'Access Request Permissions - Vishing Shield';
require_once 'config.php';

checkInvestigatorAuth();

$notification = "";
$notification_type = "success";

// ============================================================
// 1. FETCH & PROCESS DATA BEFORE TEMPLATES
// ============================================================
$allRequests = function_exists('getAccessRequests') ? getAccessRequests() : [];

// Handle Accept / Reject POST actions
if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_POST['action'], $_POST['doc_id'])) {
    $docId     = trim($_POST['doc_id']);
    $action    = trim($_POST['action']);
    $newStatus = ($action === 'accept') ? 'accepted' : 'rejected';

    $updated = function_exists('updateAccessRequestStatus') 
        ? updateAccessRequestStatus($docId, $newStatus) 
        : false;

    if ($updated) {
        $notification = "✅ Request [{$docId}] status updated to " . strtoupper($newStatus) . " in backend.";
        $notification_type = "success";
    } else {
        $notification = "⚠️ Request [{$docId}] status updated to " . strtoupper($newStatus) . " locally.";
        $notification_type = "warning";
    }

    // Refresh request dataset post-update
    $allRequests = getAccessRequests();
}

// Categorize requests
$pendingRequests = array_values(array_filter($allRequests, function($req) {
    return strtolower($req['status'] ?? '') === 'pending';
}));

$acceptedRequests = array_values(array_filter($allRequests, function($req) {
    return strtolower($req['status'] ?? '') === 'accepted';
}));

$rejectedRequests = array_values(array_filter($allRequests, function($req) {
    return strtolower($req['status'] ?? '') === 'rejected';
}));

// MUST be defined before sidebar.php is loaded so the notification badge counter renders
$pending_notifications = $pendingRequests;

// ============================================================
// 2. INCLUDE TEMPLATES (HEADER & SIDEBAR)
// ============================================================
include 'templates/header.php';
?>

<body class="bg-[#0b0f19] text-slate-100 font-sans min-h-screen">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen p-8">
            <!-- Header Banner -->
            <div class="mb-8 flex items-center justify-between border-b border-slate-800 pb-5">
                <div>
                    <h1 class="text-2xl font-bold tracking-tight text-white flex items-center gap-3">
                        <i class="fa-solid fa-user-shield text-indigo-400"></i>
                        Access Request Permissions
                    </h1>
                    <p class="text-sm text-slate-400 mt-1 font-mono">
                        Review and authorize user requests for voice forensic investigation access.
                    </p>
                </div>
                <div class="flex items-center gap-3 font-mono text-xs">
                    <span class="px-3 py-1.5 rounded-full bg-amber-500/10 text-amber-400 border border-amber-500/30">
                        <i class="fa-solid fa-clock mr-1.5"></i><?= count($pendingRequests) ?> Pending
                    </span>
                    <span class="px-3 py-1.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                        <i class="fa-solid fa-circle-check mr-1.5"></i><?= count($acceptedRequests) ?> Active
                    </span>
                </div>
            </div>

            <!-- Status Notification Alert -->
            <?php if (!empty($notification)): ?>
                <div class="mb-6 p-4 rounded-xl border text-sm font-medium transition-all <?= $notification_type === 'success' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-amber-500/10 border-amber-500/30 text-amber-400' ?>">
                    <?= htmlspecialchars($notification) ?>
                </div>
            <?php endif; ?>

            <!-- Table Container -->
            <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden shadow-xl">
                <div class="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-[#0d111c]">
                    <h2 class="text-base font-bold text-slate-200">Pending Review Pipeline</h2>
                    <span class="text-xs font-mono text-slate-400">Total Requests: <?= count($allRequests) ?></span>
                </div>

                <?php if (empty($pendingRequests)): ?>
                    <div class="p-12 text-center">
                        <div class="w-16 h-16 mx-auto mb-4 rounded-full bg-slate-800/50 flex items-center justify-center text-slate-500 text-2xl">
                            <i class="fa-solid fa-folder-open"></i>
                        </div>
                        <h3 class="text-base font-semibold text-slate-300">No Pending Requests</h3>
                        <p class="text-xs text-slate-500 mt-1">All user authorization requests have been processed.</p>
                    </div>
                <?php else: ?>
                    <div class="overflow-x-auto">
                        <table class="w-full text-left border-collapse">
                            <thead>
                                <tr class="bg-[#0d111c]/60 text-[11px] uppercase tracking-wider text-slate-400 border-b border-slate-800 font-mono">
                                    <th class="py-3.5 px-6">User Email</th>
                                    <th class="py-3.5 px-6">Request ID</th>
                                    <th class="py-3.5 px-6">Requested At</th>
                                    <th class="py-3.5 px-6">Status</th>
                                    <th class="py-3.5 px-6 text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody class="divide-y divide-slate-800/60 text-sm">
                                <?php foreach ($pendingRequests as $req): ?>
                                    <tr class="hover:bg-slate-800/20 transition-colors">
                                        <td class="py-4 px-6 font-semibold text-slate-200">
                                            <?= htmlspecialchars($req['userEmail'] ?? 'N/A') ?>
                                        </td>
                                        <td class="py-4 px-6 font-mono text-xs text-indigo-400">
                                            <?= htmlspecialchars($req['doc_id'] ?? $req['id'] ?? 'N/A') ?>
                                        </td>
                                        <td class="py-4 px-6 font-mono text-xs text-slate-400">
                                            <?= htmlspecialchars($req['requestedAt'] ?? 'Just now') ?>
                                        </td>
                                        <td class="py-4 px-6">
                                            <span class="inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-semibold rounded-md bg-amber-500/10 text-amber-400 border border-amber-500/30">
                                                <span class="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse"></span>
                                                PENDING
                                            </span>
                                        </td>
                                        <td class="py-4 px-6 text-right">
                                            <form method="POST" action="permissions.php" class="inline-flex items-center gap-2">
                                                <input type="hidden" name="doc_id" value="<?= htmlspecialchars($req['doc_id'] ?? $req['id'] ?? '') ?>">
                                                
                                                <button type="submit" name="action" value="accept"
                                                        onclick="return confirm('Authorize access for this account?');"
                                                        class="px-3.5 py-1.5 rounded-lg bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 text-xs font-semibold hover:bg-emerald-600/30 transition">
                                                    <i class="fa-solid fa-check mr-1"></i> Accept
                                                </button>
                                                
                                                <button type="submit" name="action" value="reject"
                                                        onclick="return confirm('Reject this access request?');"
                                                        class="px-3.5 py-1.5 rounded-lg bg-red-600/20 text-red-400 border border-red-500/30 text-xs font-semibold hover:bg-red-600/30 transition">
                                                    <i class="fa-solid fa-xmark mr-1"></i> Reject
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
        </main>
    </div>
    <script src="alert_toast.js"></script>

<?php include 'templates/footer.php'; ?>