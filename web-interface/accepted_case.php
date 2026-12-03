<?php
// accepted_cases.php - Directory of Accepted User Requests
require_once 'config.php';
require_once 'data/cases.php';
checkInvestigatorAuth();

// Filter cases that are marked as ACCEPTED or stored in session acceptance
$accepted_list = array_filter($FORENSIC_CASES, function($case) {
    $case_id = $case['case_id'];
    $is_session_accepted = isset($_SESSION['accepted_cases'][$case_id]);
    return $case['status'] === 'ACCEPTED' || $case['status'] === 'VERIFIED' || $is_session_accepted;
});
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Accepted Cases Directory - Voice Forensics</title>
    <style>
        body { font-family: Arial, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }
        .container { max-width: 1100px; margin: 0 auto; }
        h1 { color: #38bdf8; font-size: 24px; border-bottom: 2px solid #1e293b; padding-bottom: 12px; }
        .card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 16px; margin-top: 20px; }
        .case-card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 18px; }
        .phone { font-size: 18px; font-weight: bold; color: #f43f5e; font-family: monospace; }
        .meta { font-size: 13px; color: #94a3b8; margin: 8px 0 16px 0; }
        .badge { display: inline-block; padding: 4px 8px; border-radius: 4px; font-size: 11px; font-weight: bold; }
        .badge-spoof { background: #4c0519; color: #fda4af; }
        .badge-authentic { background: #064e3b; color: #6ee7b7; }
        .btn-analyze { display: block; text-align: center; background: #0284c7; color: #fff; text-decoration: none; padding: 10px; border-radius: 6px; font-weight: bold; margin-top: 10px; }
        .btn-analyze:hover { background: #0369a1; }
    </style>
</head>
<body>
<div class="container">
    <h1>Accepted User Requests for Analysis</h1>

    <?php if (empty($accepted_list)): ?>
        <p style="color: #94a3b8;">No accepted user requests currently pending analysis.</p>
    <?php else: ?>
        <div class="card-grid">
            <?php foreach ($accepted_list as $case): ?>
                <div class="case-card">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <span class="phone"><?= htmlspecialchars($case['phone_number']) ?></span>
                        <span class="badge <?= $case['verdict'] === 'SPOOF' ? 'badge-spoof' : 'badge-authentic' ?>">
                            <?= htmlspecialchars($case['verdict']) ?>
                        </span>
                    </div>
                    <div class="meta">
                        <div><strong>Case ID:</strong> <?= htmlspecialchars($case['case_id']) ?></div>
                        <div><strong>Call ID:</strong> <?= htmlspecialchars($case['call_id']) ?></div>
                        <div><strong>Received:</strong> <?= htmlspecialchars($case['timestamp']) ?></div>
                        <div><strong>Duration:</strong> <?= htmlspecialchars($case['duration']) ?></div>
                    </div>
                    
                    <!-- Direct Link to Analysis Page -->
                    <a href="forensics.php?case_id=<?= urlencode($case['case_id']) ?>" class="btn-analyze">
                        🔬 Analyze Number & Audio
                    </a>
                </div>
            <?php endforeach; ?>
        </div>
    <?php endif; ?>
</div>
<script src="alert_toast.js"></script>
</body>
</html>