"<?php
// web-interface/alert-poller.php
require_once 'config.php';

header('Content-Type: application/json');

if (!isset($_SESSION['investigator_logged_in']) || $_SESSION['investigator_logged_in'] !== true) {
    echo json_encode(['status' => 'unauthorized']);
    exit;
}

// Fetch access requests to know which users are accepted/authorized
$authorizedRequests = getAccessRequests();
$authorizedEmails = [];

foreach ($authorizedRequests as $req) {
    if (strtolower($req['status']) === 'accepted') {
        $authorizedEmails[] = strtolower($req['userEmail']);
    }
}

if (empty($authorizedEmails)) {
    echo json_encode(['new_alerts' => []]);
    exit;
}

// Check Firestore for intercepted call logs
$projectId = "vishing-project-fyp"; // Replace with your actual project ID
$url = "https://firestore.googleapis.com/v1/projects/vishing-project-fyp/databases/(default)/documents/intercepted_calls";

$ch = curl_init();
curl_setopt($ch, CURLOPT_URL, $url);
curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
curl_setopt($ch, CURLOPT_TIMEOUT, API_TIMEOUT);
curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);

$response = curl_exec($ch);
$httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

$newAlerts = [];

if ($httpCode === 200 && $response) {
    $json = json_decode($response, true);
    if (isset($json['documents']) && is_array($json['documents'])) {
        foreach ($json['documents'] as $doc) {
            $fields = $doc['fields'] ?? [];
            $userEmail = strtolower($fields['userEmail']['stringValue'] ?? $fields['user_email']['stringValue'] ?? '');
            
            // Only alert if the user has been accepted by the investigator
            if (in_array($userEmail, $authorizedEmails)) {
                $phoneNumber = $fields['phoneNumber']['stringValue'] ?? $fields['caller_id']['stringValue'] ?? 'Unknown Caller';
                $riskScore = $fields['riskScore']['doubleValue'] ?? $fields['riskScore']['integerValue'] ?? 0.95;
                $timestamp = $fields['timestamp']['stringValue'] ?? date('Y-m-d H:i:s');
                $docId = end(explode('/', $doc['name']));

                $newAlerts[] = [
                    'id'          => $docId,
                    'userEmail'   => $userEmail,
                    'phoneNumber' => $phoneNumber,
                    'riskScore'   => $riskScore,
                    'timestamp'   => $timestamp,
                ];
            }
        }
    }
}

echo json_encode(['new_alerts' => $newAlerts]);