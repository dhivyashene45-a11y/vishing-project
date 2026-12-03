<?php
// notifications.php - Permission Requests Center
$page_title = 'Notifications - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();

$message = '';$message_type = '';

// Handle Accept/Reject
if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_POST['action'],$_POST['doc_id'])) {
    $docId =$_POST['doc_id'];
    $action =$_POST['action'];
    $newStatus = ($action === 'accept') ? 'accepted' : 'rejected';
    
    updateFirestoreStatus($docId, $newStatus);$message = "Permission request " . strtoupper($newStatus) . " successfully.";
    $message_type = ($action === 'accept') ? 'success' : 'danger';
}

// Get all access requests
$all_requests = getFirestoreAccessRequests();

// Enrich each request with real Firestore spoofed/total call counts
// Enrich each request with real Firestore spoofed/total call counts
$allLogs = fetchAllFirestoreCallLogs();
foreach ($all_requests as &$r) {
    $email = strtolower(trim($r['userEmail'] ?? ''));
    $userLogs = array_filter($allLogs, function ($l) use ($email) {
        $logEmail = strtolower(trim($l['userEmail'] ?? ''));
        return ($logEmail === $email) || ($logEmail === '');
    });
    if (!empty($userLogs)) {
        $r['totalCalls']   = count($userLogs);
        $r['spoofedCalls'] = count(array_filter($userLogs, fn($l) => !empty($l['is_spoofed'])));
        $r['realCalls']    = $r['totalCalls'] - $r['spoofedCalls'];
    }
}
unset($r);

// Separate by status
$pending_requests  = array_values(array_filter($all_requests, fn($r) =>$r['status'] === 'pending'));
$accepted_requests = array_values(array_filter($all_requests, fn($r) =>$r['status'] === 'accepted'));
$rejected_requests = array_values(array_filter($all_requests, fn($r) =>$r['status'] === 'rejected'));

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php 
        $pending_notifications =$pending_requests;
        include 'templates/sidebar.php'; 
        ?>

        <main class="ml-64 flex-1 p-6 min-h-screen">
            <!-- Header -->
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 font-sans tracking-tight">📬 Permission Requests Center</h2>
                    <p class="text-xs text-slate-400 font-mono">Manage mobile access requests from users</p>
                </div>
                <div class="flex items-center gap-4">
                    <span class="px-3 py-1.5 text-xs font-mono font-semibold rounded-full bg-amber-500/20 text-amber-400 border border-amber-500/30">
                        <i class="fa-solid fa-clock mr-2"></i><?php echo count($pending_requests); ?> Pending
                    </span>
                </div>
            </header>

            <div class="p-6 space-y-6">
                <!-- Success/Error Message -->
                <?php if ($message): ?>
                <div class="p-4 rounded-xl border <?php echo $message_type === 'success' ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400' : 'bg-red-500/10 border-red-500/30 text-red-400'; ?>">
                    <i class="fa-solid fa-<?php echo $message_type === 'success' ? 'check-circle' : 'exclamation-circle'; ?> mr-2"></i>
                    <?php echo htmlspecialchars($message); ?>
                </div>
                <?php endif; ?>

                <!-- Stats -->
                <div class="grid grid-cols-3 gap-4">
                    <div class="bg-[#111625] rounded-xl p-5 border border-amber-500/30 card-hover">
                        <p class="text-xs text-amber-400 font-mono uppercase">Pending Requests</p>
                        <p class="text-3xl font-bold text-amber-400 font-mono mt-2"><?php echo count($pending_requests); ?></p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-emerald-500/30 card-hover">
                        <p class="text-xs text-emerald-400 font-mono uppercase">Accepted</p>
                        <p class="text-3xl font-bold text-emerald-400 font-mono mt-2"><?php echo count($accepted_requests); ?></p>
                    </div>
                    <div class="bg-[#111625] rounded-xl p-5 border border-red-500/30 card-hover">
                        <p class="text-xs text-red-400 font-mono uppercase">Rejected</p>
                        <p class="text-3xl font-bold text-red-400 font-mono mt-2"><?php echo count($rejected_requests); ?></p>
                    </div>
                </div>

                <!-- Pending Requests -->
                <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800">
                        <h3 class="text-base font-bold text-slate-100 font-sans">⏳ Pending Permission Requests</h3>
                        <p class="text-xs text-slate-400 font-mono">Users awaiting your approval to access forensic data</p>
                    </div>
                    
                    <?php if (empty($pending_requests)): ?>
                    <div class="p-8 text-center text-slate-400">
                        <i class="fa-solid fa-check-circle text-4xl text-emerald-400 mb-3"></i>
                        <p>No pending requests. All caught up!</p>
                    </div>
                    <?php else: ?>
                    <div class="divide-y divide-slate-800/60">
                        <?php foreach ($pending_requests as$req): ?>
                        <div class="p-6 hover:bg-slate-800/30 transition">
                            <div class="flex items-start justify-between">
                                <div class="flex items-start gap-4">
                                    <div class="w-12 h-12 rounded-full bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center flex-shrink-0">
                                        <i class="fa-solid fa-mobile-screen text-indigo-400 text-lg"></i>
                                    </div>
                                    <div>
                                        <h4 class="text-sm font-bold text-slate-100 font-sans"><?php echo htmlspecialchars($req['userEmail']); ?></h4>
                                        <p class="text-xs text-slate-400 font-mono mt-1">Request ID: <?php echo htmlspecialchars($req['id']); ?></p>
                                        <div class="flex gap-4 mt-3 text-xs">
                                            <span class="text-slate-400">
                                                <i class="fa-solid fa-phone mr-1 text-indigo-400"></i>
                                                <strong class="text-slate-200"><?php echo $req['totalCalls']; ?></strong> Total Calls
                                            </span>
                                            <span class="text-slate-400">
                                                <i class="fa-solid fa-triangle-exclamation mr-1 text-red-400"></i>
                                                <strong class="text-red-400"><?php echo $req['spoofedCalls']; ?></strong> Spoofed
                                            </span>
                                            <span class="text-slate-400">
                                                <i class="fa-solid fa-check mr-1 text-emerald-400"></i>
                                                <strong class="text-emerald-400"><?php echo $req['realCalls']; ?></strong> Real
                                            </span>
                                        </div>
                                        <p class="text-[10px] text-slate-500 font-mono mt-2">
                                            <i class="fa-regular fa-clock mr-1"></i>Requested: <?php echo $req['requestedAt']; ?>
                                        </p>
                                    </div>
                                </div>
                                <div class="flex items-center gap-2">
                                    <form method="POST" style="display:inline;">
                                        <input type="hidden" name="doc_id" value="<?php echo htmlspecialchars($req['doc_id']); ?>">
                                        <button type="submit" name="action" value="accept" class="px-4 py-2 bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 rounded-lg text-xs font-semibold hover:bg-emerald-600/30 transition">
                                            <i class="fa-solid fa-check mr-1"></i>Accept
                                        </button>
                                        <button type="submit" name="action" value="reject" class="px-4 py-2 bg-red-600/20 text-red-400 border border-red-500/30 rounded-lg text-xs font-semibold hover:bg-red-600/30 transition">
                                            <i class="fa-solid fa-xmark mr-1"></i>Reject
                                        </button>
                                    </form>
                                </div>
                            </div>
                        </div>
                        <?php endforeach; ?>
                    </div>
                    <?php endif; ?>
                </div>

                <!-- History (Accepted + Rejected) -->
                <div class="grid grid-cols-2 gap-6">
                    <!-- Accepted -->
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                        <div class="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
                            <h3 class="text-sm font-bold text-emerald-400 font-sans">✅ Accepted Requests</h3>
                            <span class="text-xs text-slate-400 font-mono"><?php echo count($accepted_requests); ?></span>
                        </div>
                        <div class="divide-y divide-slate-800/60 max-h-64 overflow-y-auto">
                            <?php if (empty($accepted_requests)): ?>
                            <p class="p-4 text-xs text-slate-500 text-center">No accepted requests</p>
                            <?php else: ?>
                            <?php foreach ($accepted_requests as$req): ?>
                            <div class="p-4 hover:bg-slate-800/30 transition">
                                <div class="flex items-center gap-3">
                                    <i class="fa-solid fa-check-circle text-emerald-400"></i>
                                    <div class="flex-1 min-w-0">
                                        <p class="text-xs font-semibold text-slate-200 truncate"><?php echo htmlspecialchars($req['userEmail']); ?></p>
                                        <p class="text-[10px] text-slate-500 font-mono"><?php echo $req['requestedAt']; ?> • <?php echo$req['spoofedCalls']; ?> Spoofed</p>
                                    </div>
                                    <a href="calls.php?user_email=<?php echo urlencode($req['userEmail']); ?>" class="text-[10px] text-indigo-400 hover:text-indigo-300 font-mono">
                                        View Spoofed Calls →
                                    </a>
                                </div>
                            </div>
                            <?php endforeach; ?>
                            <?php endif; ?>
                        </div>
                    </div>

                    <!-- Rejected -->
                    <div class="bg-[#111625] rounded-xl border border-slate-800/80 overflow-hidden">
                        <div class="px-6 py-4 border-b border-slate-800 flex justify-between items-center">
                            <h3 class="text-sm font-bold text-red-400 font-sans">❌ Rejected Requests</h3>
                            <span class="text-xs text-slate-400 font-mono"><?php echo count($rejected_requests); ?></span>
                        </div>
                        <div class="divide-y divide-slate-800/60 max-h-64 overflow-y-auto">
                            <?php if (empty($rejected_requests)): ?>
                            <p class="p-4 text-xs text-slate-500 text-center">No rejected requests</p>
                            <?php else: ?>
                            <?php foreach ($rejected_requests as$req): ?>
                            <div class="p-4 hover:bg-slate-800/30 transition">
                                <div class="flex items-center gap-3">
                                    <i class="fa-solid fa-times-circle text-red-400"></i>
                                    <div class="flex-1 min-w-0">
                                        <p class="text-xs font-semibold text-slate-200 truncate"><?php echo htmlspecialchars($req['userEmail']); ?></p>
                                        <p class="text-[10px] text-slate-500 font-mono"><?php echo $req['requestedAt']; ?></p>
                                    </div>
                                </div>
                            </div>
                            <?php endforeach; ?>
                            <?php endif; ?>
                        </div>
                    </div>
                </div>
            </div>
        </main>
    </div>
    <script src="alert_toast.js"></script>
    </body>

<?php include 'templates/footer.php'; ?>