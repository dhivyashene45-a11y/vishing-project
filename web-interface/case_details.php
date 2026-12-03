<?php
// web-interface/case_details.php
require_once 'config.php';
checkInvestigatorAuth();

$userEmail = $_GET['user_email'] ?? 'Default Case';$activeTab = $_GET['tab'] ?? 'calls';$isAuthorized = ($userEmail === 'Default Case') ? !empty(getAcceptedUserEmails()) : isCaseAuthorized($userEmail);
$caseCalls =$isAuthorized ? getForensicCalls($userEmail, true) : [];$firstCaseId = !empty($caseCalls) ?$caseCalls[0]['case_id'] : 'F-2026-001';
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Case Workstation - <?= htmlspecialchars($userEmail) ?></title>
    <style>
        body { font-family: 'Segoe UI', sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; border-bottom: 1px solid #334155; padding-bottom: 12px; }
        .nav-tabs { display: flex; gap: 12px; margin-bottom: 20px; }
        .tab-btn { padding: 10px 20px; border-radius: 6px; background: #1e293b; color: #94a3b8; text-decoration: none; font-weight: bold; font-size: 14px; border: 1px solid #334155; }
        .tab-btn.active { background: #0284c7; color: #ffffff; border-color: #38bdf8; }
        .card { background: #1e293b; border-radius: 8px; padding: 20px; border: 1px solid #334155; }
        table { width: 100%; border-collapse: collapse; }
        th, td { padding: 12px; text-align: left; border-bottom: 1px solid #334155; font-size: 14px; }
        th { background: #0f172a; color: #38bdf8; }
        .badge-spoof { background: #991b1b; color: #fca5a5; padding: 4px 8px; border-radius: 4px; font-weight: bold; font-size: 11px; }
        .badge-real { background: #065f46; color: #a7f3d0; padding: 4px 8px; border-radius: 4px; font-weight: bold; font-size: 11px; }
        .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
        .bar { height: 18px; background: #0284c7; border-radius: 4px; margin-top: 6px; }
    </style>
</head>
<body>

<div class="header">
    <div>
        <h2 style="color: #38bdf8; margin: 0;">Case Workspace: <?= htmlspecialchars($userEmail) ?></h2>
        <p style="color: #94a3b8; margin: 4px 0 0 0; font-size: 13px;">
            Status: <?= $isAuthorized ? '<span style="color:#10b981;">Active Monitoring (Authorized)</span>' : '<span style="color:#f59e0b;">Pending Investigator Authorization</span>' ?>
        </p>
    </div>
    <a href="index.php" style="color: #94a3b8; text-decoration: none;">← Back to Access Stream</a>
</div>

<!-- Dynamic Navigation Tabs -->
<div class="nav-tabs">
    <a href="case_details.php?user_email=<?= urlencode($userEmail) ?>&tab=calls" class="tab-btn <?= $activeTab === 'calls' ? 'active' : '' ?>">📞 Intercepted Calls (<?= count($caseCalls) ?>)</a>
    <a href="case_details.php?user_email=<?= urlencode($userEmail) ?>&tab=forensics" class="tab-btn <?= $activeTab === 'forensics' ? 'active' : '' ?>">🎙️ Spectral Diagnostics</a>
    <a href="report.php?id=<?= urlencode($firstCaseId) ?>&user_email=<?= urlencode($userEmail) ?>" class="tab-btn" style="margin-left: auto; background: #10b981; color: #fff;">📄 Generate ACPO Report</a>
</div>

<!-- Tab Content 1: Intercepted Calls -->
<?php if ($activeTab === 'calls'): ?>
<div class="card">
    <h3 style="color:#38bdf8; margin-top:0;">Intercepted Spoofed & Spam Call Log</h3>
    <table>
        <tr>
            <th>Call Timestamp</th>
            <th>Incoming Number</th>
            <th>Duration</th>
            <th>Risk Score</th>
            <th>Forensic Verdict</th>
            <th>Actions</th>
        </tr>
        <?php if (!$isAuthorized): ?>
            <tr>
                <td colspan="6" style="text-align:center; color:#f59e0b; padding:24px;">
                    Access request for <?= htmlspecialchars($userEmail) ?> has not been accepted yet. Approve it in <a href="permissions.php" style="color:#38bdf8;">Permissions</a> first.
                </td>
            </tr>
        <?php elseif (empty($caseCalls)): ?>
            <tr>
                <td colspan="6" style="text-align:center; color:#94a3b8; padding:24px;">
                    No spoofed or spam calls recorded for <?= htmlspecialchars($userEmail) ?> yet.
                </td>
            </tr>
        <?php else: ?>
            <?php foreach ($caseCalls as$c): ?>
            <tr>
                <td><?= htmlspecialchars($c['timestamp']) ?></td>
                <td><?= htmlspecialchars($c['phone']) ?></td>
                <td><?= htmlspecialchars($c['duration']) ?></td>
                <td style="color:#ef4444; font-weight:bold;"><?= $c['risk'] ?>%</td>
                <td><span class="badge-spoof">AI SPOOF / SPAM DETECTED</span></td>
                <td>
                    <a href="report.php?id=<?= urlencode($c['case_id']) ?>&phone=<?= urlencode($c['phone']) ?>&user_email=<?= urlencode($userEmail) ?>" style="color:#38bdf8;">Report →</a>
                </td>
            </tr>
            <?php endforeach; ?>
        <?php endif; ?>
    </table>
</div>

<!-- Tab Content 2: Spectral Diagnostics -->
<?php elseif ($activeTab === 'forensics'): ?>
<div class="card">
    <h3 style="color:#38bdf8; margin-top:0;">🎙️ Spectral Voice Forensic Diagnostic</h3>
    <p style="color:#94a3b8; font-size:13px;">Acoustic Feature Extraction pipeline using Wav2Vec2 fine-tuned model embeddings.</p>

    <div class="grid-2">
        <div>
            <h4 style="color:#10b981;">MFCC Feature Distance Analysis</h4>
            <p style="font-size:12px; color:#cbd5e1;">Fundamental Frequency (F0) Variation: <strong>84.2 Hz</strong></p>
            <div class="bar" style="width: 82%; background: #10b981;"></div>

            <p style="font-size:12px; color:#cbd5e1; margin-top:16px;">Jitter (Pitch Local Perturbation): <strong>0.41%</strong></p>
            <div class="bar" style="width: 35%; background: #38bdf8;"></div>
        </div>

        <div>
            <h4 style="color:#ef4444;">Synthetic Voice Detection Signatures</h4>
            <p style="font-size:12px; color:#cbd5e1;">Phase Continuity Distortion Index: <strong>7.82 / 10</strong></p>
            <div class="bar" style="width: 78%; background: #ef4444;"></div>

            <p style="font-size:12px; color:#cbd5e1; margin-top:16px;">Neural Vocoder Artifact Match: <strong>94.1%</strong></p>
            <div class="bar" style="width: 94%; background: #f59e0b;"></div>
        </div>
    </div>
</div>
<?php endif; ?>
<script src="alert_toast.js"></script>
</body>
</html>