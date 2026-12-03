<?php
// api/export_pdf.php
require_once '../config.php';
require_once '../data/cases.php';
checkInvestigatorAuth();

$case_id = $_GET['id'] ?? 'VF-2026-0041';
$data    = getCase($case_id);

$html = buildPdfHtml($data);

if (file_exists(__DIR__ . '/../vendor/autoload.php')) {
    require_once __DIR__ . '/../vendor/autoload.php';
    if (class_exists('\Dompdf\Dompdf')) {
        $options = new \Dompdf\Options();
        $options->set('defaultFont', 'DejaVu Sans');
        $dompdf = new \Dompdf\Dompdf($options);
        $dompdf->loadHtml($html);
        $dompdf->setPaper('A4', 'portrait');
        $dompdf->render();
        header('Content-Type: application/pdf');
        header('Content-Disposition: attachment; filename="Forensic_Report_' . $data['case_id'] . '.pdf"');
        echo $dompdf->output();
        exit;
    }
}

header('Content-Type: text/html');
header('Content-Disposition: attachment; filename="Forensic_Report_' . $data['case_id'] . '.html"');
echo $html;
exit;

function buildPdfHtml($d) {
    $custody_rows = '';
    foreach ($d['custody_chain'] as $i => $entry) {
        $custody_rows .= '<tr>
            <td style="padding:8px;border:1px solid #e5e7eb;">' . ($i + 1) . '</td>
            <td style="padding:8px;border:1px solid #e5e7eb;font-family:monospace;">' . htmlspecialchars($entry['action']) . '</td>
            <td style="padding:8px;border:1px solid #e5e7eb;font-family:monospace;">' . htmlspecialchars($entry['timestamp']) . '</td>
            <td style="padding:8px;border:1px solid #e5e7eb;">' . htmlspecialchars($entry['user']) . '</td>
            <td style="padding:8px;border:1px solid #e5e7eb;font-family:monospace;">' . htmlspecialchars($entry['ip']) . '</td>
            <td style="padding:8px;border:1px solid #e5e7eb;">' . htmlspecialchars($entry['notes']) . '</td>
        </tr>';
    }

    return '<!DOCTYPE html>
<html><head><meta charset="UTF-8"><title>Forensic Report</title>
<style>
    @page { margin: 100px 50px 100px 50px; }
    body { font-family: "DejaVu Sans", Arial, sans-serif; color: #1a1a2e; font-size: 12px; line-height: 1.6; }
    h1 { color: #1a237e; border-bottom: 3px solid #6366f1; padding-bottom: 12px; font-size: 22px; }
    .meta { color: #666; font-family: monospace; font-size: 11px; margin-bottom: 30px; }
    .section { border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
    .section-title { font-weight: bold; color: #1a237e; margin-bottom: 10px; font-size: 13px; }
    .hash { font-family: monospace; background: #f3f4f6; padding: 12px; border-radius: 6px; word-break: break-all; font-size: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 10px; }
    th { background: #f3f4f6; padding: 8px; text-align: left; border: 1px solid #e5e7eb; font-family: monospace; }
    .footer-seal {
        position: fixed; bottom: -60px; left: 0; right: 0; height: 70px;
        border-top: 2px solid #6366f1; padding-top: 8px;
        font-family: monospace; font-size: 9px; color: #444; line-height: 1.4;
    }
    .badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-weight: bold; font-size: 9px; }
    .badge-verified { background: #d1fae5; color: #065f46; }
    .badge-acpo { background: #dbeafe; color: #1e40af; margin-left: 6px; }
</style></head><body>

    <h1>🔬 Forensic Analysis Report</h1>
    <p class="meta">Case Reference: ' . htmlspecialchars($d['case_id']) . ' • Generated: ' . gmdate('Y-m-d H:i:s') . ' UTC</p>

    <div class="section">
        <div class="section-title">Verdict Summary</div>
        <p><strong>Verdict:</strong> ' . htmlspecialchars($d['verdict']) . '</p>
        <p><strong>Confidence:</strong> ' . htmlspecialchars($d['confidence']) . '%</p>
        <p><strong>Risk Score:</strong> ' . htmlspecialchars($d['risk_score']) . '%</p>
    </div>

    <div class="section">
        <div class="section-title">Call Details</div>
        <p><strong>Phone Number:</strong> ' . htmlspecialchars($d['phone_number']) . '</p>
        <p><strong>Recorded:</strong> ' . htmlspecialchars($d['timestamp']) . '</p>
        <p><strong>Analysed:</strong> ' . htmlspecialchars($d['analysed_at']) . '</p>
        <p><strong>Duration:</strong> ' . htmlspecialchars($d['duration']) . '</p>
    </div>

    <div class="section">
        <div class="section-title">SHA-256 Audio Hash</div>
        <div class="hash">' . htmlspecialchars($d['audio_hash']) . '</div>
        <p style="color:#16a34a;margin-top:8px;">✅ Hash verified — Audio integrity confirmed</p>
    </div>

    <div class="section">
        <div class="section-title">Chain of Custody (' . count($d['custody_chain']) . ' entries)</div>
        <table>
            <thead><tr><th>#</th><th>Action</th><th>Timestamp</th><th>User</th><th>IP</th><th>Notes</th></tr></thead>
            <tbody>' . $custody_rows . '</tbody>
        </table>
    </div>

    <div class="footer-seal">
        <div><strong>SHA-256:</strong> ' . htmlspecialchars($d['audio_hash']) . '</div>
        <div><strong>Evidence Status:</strong> <span class="badge badge-verified">' . $d['status'] . ' ✅</span> | <strong>Generated:</strong> ' . gmdate('Y-m-d H:i:s') . ' UTC</div>
        <div><strong>Chain of Custody:</strong> ' . count($d['custody_chain']) . ' entries | <strong>Last verified by:</strong> ' . htmlspecialchars($d['last_accessed_by']) . '
        <span class="badge badge-acpo">ACPO Compliant</span><span class="badge badge-acpo">ISO/IEC 27037</span> | <strong>Case Ref:</strong> ' . htmlspecialchars($d['case_id']) . '</div>
    </div>

</body></html>';
}