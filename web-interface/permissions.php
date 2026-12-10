<?php
// web-interface/permissions.php - Permission & Access Request Management
$page_title = 'Access Request Permissions - Vishing Shield';
require_once 'config.php';

checkInvestigatorAuth();

[$notification, $notification_type] = handleDecision();
$allRequests = getAccessRequests();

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

        <main class="ml-64 flex-1 min-w-0 min-h-screen p-8">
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

            <?= backendNotice() ?>
            <!-- Status Notification Alert -->
            <?php if (!empty($notification)): ?>
                <div data-live-keep class="mb-6 p-4 rounded-xl border text-sm font-medium transition-all <?= $notification_type === 'success' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-amber-500/10 border-amber-500/30 text-amber-400' ?>">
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
                    <div class="vs-scroll">
                        <table class="vs-table vs-padded text-sm" style="min-width:58rem">
                            <colgroup><col style="width:15rem"><col style="width:14rem"><col style="width:12rem"><col style="width:7rem"><col style="width:13rem"></colgroup>
                            <thead>
                                <tr class="bg-[#0d111c]/60 text-[11px] uppercase tracking-wider border-b border-slate-800 font-mono">
                                    <th scope="col">User Email</th>
                                    <th scope="col">Request ID</th>
                                    <th scope="col">Requested At</th>
                                    <th scope="col">Status</th>
                                    <th scope="col" class="text-right">Actions</th>
                                </tr>
                            </thead>
                            <tbody>
                                <?php foreach ($pendingRequests as $req): ?>
                                    <tr class="hover:bg-slate-800/20 transition-colors">
                                        <td class="font-semibold text-slate-200">
                                            <?= htmlspecialchars($req['userEmail'] ?? 'N/A') ?>
                                        </td>
                                        <td class="font-mono text-xs text-indigo-400">
                                            <?= htmlspecialchars($req['doc_id'] ?? $req['id'] ?? 'N/A') ?>
                                        </td>
                                        <td class="font-mono text-xs text-slate-400">
                                            <?= htmlspecialchars($req['requestedAt'] ?? '—') ?>
                                        </td>
                                        <td>
                                            <span class="inline-flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-mono font-semibold rounded-md bg-amber-500/10 text-amber-400 border border-amber-500/30">
                                                <span class="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse"></span>
                                                PENDING
                                            </span>
                                        </td>
                                        <td class="text-right">
                                            <form method="POST" action="permissions.php" class="inline-flex items-center gap-2">
                                                <?= csrfField() ?>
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

                <?php if ($rejectedRequests): ?>
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 p-5 mt-6">
                    <h2 class="text-base font-bold text-slate-200 mb-1">Declined (user is still sharing)</h2>
                    <p class="text-xs text-slate-500 mb-3">You declined these users. They still share with you, so you can accept them. If they share again, they come back as pending.</p>
                    <?php foreach ($rejectedRequests as $req): ?>
                    <div class="flex items-center justify-between border-t border-slate-800/60 py-3">
                        <span class="font-mono text-sm text-slate-300"><?= htmlspecialchars($req['userEmail'] ?? '') ?></span>
                        <form method="POST" action="permissions.php">
                            <?= csrfField() ?>
                            <input type="hidden" name="doc_id" value="<?= htmlspecialchars($req['doc_id'] ?? '') ?>">
                            <button type="submit" name="action" value="accept"
                                    onclick="return confirm('Accept this user now?');"
                                    class="px-3.5 py-1.5 rounded-lg bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 text-xs font-semibold hover:bg-emerald-600/30 transition">
                                <i class="fa-solid fa-check mr-1"></i> Accept
                            </button>
                        </form>
                    </div>
                    <?php endforeach; ?>
                </div>
                <?php endif; ?>
            </div>
        </main>
    </div>
    <script src="live.js"></script>
    <script src="alert_toast.js"></script>

<?php include 'templates/footer.php'; ?>