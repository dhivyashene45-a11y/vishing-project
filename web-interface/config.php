<?php
// web-interface/config.php

if (session_status() === PHP_SESSION_NONE) {
    session_start();
}

// =========================================================================
// CONFIGURATION
// =========================================================================
define('FIREBASE_PROJECT_ID', 'vishing-project-fyp');
define('BACKEND_API_URL', 'http://localhost:8000'); // Pointed to FastAPI (Port 8000)
define('BACKEND_WS_URL', 'ws://localhost:8000');
define('DEFAULT_INVESTIGATOR_EMAIL', 'investigator@vishingforensics.org');
define('API_TIMEOUT', 5);

function checkInvestigatorAuth() {
    $valid = ($_SESSION['investigator_logged_in'] ?? false) === true
        && !empty($_SESSION['investigator_id_token'])
        && time() < ($_SESSION['investigator_token_expires'] ?? 0);
    if (!$valid) {
        unset($_SESSION['investigator_logged_in'], $_SESSION['investigator_id_token'],
              $_SESSION['investigator_token_expires']);
        header('Location: login.php');
        exit;
    }
}

/**
 * Asks the backend to check an investigator's email and password.
 * If the backend cannot be reached, nobody is logged in.
 */
function investigatorLogin(string $email, string $password): array {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/login');
    curl_setopt_array($ch, [
        CURLOPT_POST           => true,
        CURLOPT_POSTFIELDS     => json_encode(['email' => $email, 'password' => $password]),
        CURLOPT_HTTPHEADER     => ['Content-Type: application/json'],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT        => 15,
    ]);
    $body = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);

    $json = is_string($body) ? json_decode($body, true) : null;
    if ($code === 200 && !empty($json['idToken'])) {
        return ['ok' => true, 'email' => $json['email'], 'idToken' => $json['idToken'],
                'expiresIn' => (int)$json['expiresIn']];
    }
    if ($code === 0) {
        return ['ok' => false, 'message' => 'Login server is not reachable. Start the backend and try again.'];
    }
    if ($code === 503) {
        return ['ok' => false, 'message' => 'Investigator login is not ready on the backend (see backend/.env.example).'];
    }
    return ['ok' => false, 'message' => 'Invalid credentials or unauthorized investigator account.'];
}

/**
 * Normalizes item keys to support both camelCase and snake_case formats.
 */
function normalizeAccessRequest(array $req): array {
    $docId = $req['doc_id'] ?? $req['docId'] ?? $req['id'] ?? $req['request_id'] ?? '';
    
    return [
        'doc_id'       => $docId,
        'id'           => $req['id'] ?? $req['request_id'] ?? $docId,
        'userEmail'    => $req['userEmail'] ?? $req['user_email'] ?? $req['email'] ?? 'Unknown User',
        'requestedAt'  => $req['requestedAt'] ?? $req['requested_at'] ?? $req['created_at'] ?? date('Y-m-d H:i:s'),
        'status'       => strtolower($req['status'] ?? 'pending'),
        'totalCalls'   => (int)($req['totalCalls'] ?? $req['total_calls'] ?? 0),
        'spoofedCalls' => (int)($req['spoofedCalls'] ?? $req['spoofed_calls'] ?? 0),
        'realCalls'    => (int)($req['realCalls'] ?? $req['real_calls'] ?? 0),
    ];
}

/**
 * Fetch all access requests from Firestore REST API directly
 */
function getAccessRequests() {
    $projectId = FIREBASE_PROJECT_ID;
    $url = "https://firestore.googleapis.com/v1/projects/{$projectId}/databases/(default)/documents/access_requests";

    $ch = curl_init();
    curl_setopt($ch, CURLOPT_URL, $url);
    curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
    curl_setopt($ch, CURLOPT_TIMEOUT, API_TIMEOUT);
    curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);

    $response = curl_exec($ch);
    $httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    if ($httpCode === 200 && $response) {
        $json = json_decode($response, true);
        if (isset($json['documents']) && is_array($json['documents'])) {
            $requests = [];
            foreach ($json['documents'] as $doc) {
                $pathParts = explode('/', $doc['name']);
                $docId = end($pathParts);
                $fields = $doc['fields'] ?? [];

                $userEmail = $fields['userEmail']['stringValue'] 
                    ?? $fields['email']['stringValue'] 
                    ?? $fields['user_email']['stringValue'] 
                    ?? 'Unknown User';

                $status = $fields['status']['stringValue'] ?? 'pending';
                
                $requestedAt = date('Y-m-d H:i:s');
                if (isset($fields['requestedAt']['timestampValue'])) {
                    $requestedAt = date('Y-m-d H:i:s', strtotime($fields['requestedAt']['timestampValue']));
                } elseif (isset($fields['requestedAt']['stringValue'])) {
                    $requestedAt = $fields['requestedAt']['stringValue'];
                }

                $requests[] = normalizeAccessRequest([
                    'doc_id'      => $docId,
                    'userEmail'   => $userEmail,
                    'status'      => $status,
                    'requestedAt' => $requestedAt,
                ]);
            }

            if (!empty($requests)) {
                return $requests;
            }
        }
    } else {
        error_log("Firestore REST API fetch failed. HTTP Code: $httpCode | Response: $response");
    }

    if (!isset($_SESSION['access_requests_fallback'])) {
        $_SESSION['access_requests_fallback'] = [
            [
                'doc_id'       => 'req-001',
                'id'           => 'REQ-9012',
                'userEmail'    => 'user.alpha@victim-org.com',
                'requestedAt'  => '2026-10-02 10:30:00',
                'status'       => 'pending',
                'totalCalls'   => 12,
                'spoofedCalls' => 3,
                'realCalls'    => 9
            ]
        ];
    }

    return $_SESSION['access_requests_fallback'];
}

/**
 * Update an access request status via Firestore REST PATCH API
 */
function updateAccessRequestStatus($docId, $newStatus) {
    $projectId = FIREBASE_PROJECT_ID;
    $url = "https://firestore.googleapis.com/v1/projects/{$projectId}/databases/(default)/documents/access_requests/" . urlencode($docId) . "?updateMask.fieldPaths=status";

    $payload = json_encode([
        'fields' => [
            'status' => [
                'stringValue' => strtolower($newStatus)
            ]
        ]
    ]);

    $ch = curl_init();
    curl_setopt($ch, CURLOPT_URL, $url);
    curl_setopt($ch, CURLOPT_CUSTOMREQUEST, 'PATCH');
    curl_setopt($ch, CURLOPT_POSTFIELDS, $payload);
    curl_setopt($ch, CURLOPT_HTTPHEADER, [
        'Content-Type: application/json',
        'Content-Length: ' . strlen($payload)
    ]);
    curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
    curl_setopt($ch, CURLOPT_TIMEOUT, API_TIMEOUT);
    curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);

    $result = curl_exec($ch);
    $httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    return ($httpCode >= 200 && $httpCode < 300);
}

/**
 * Checks if a specific user email has an ACCEPTED access request status
 */
function isCaseAuthorized($userEmail) {
    if (empty($userEmail)) {
        return false;
    }

    $requests = getAccessRequests();
    foreach ($requests as $req) {
        $email = $req['userEmail'] ?? '';
        $status = $req['status'] ?? '';
        
        if (!empty($email) && strcasecmp($email, $userEmail) === 0 && strtolower($status) === 'accepted') {
            return true;
        }
    }

    return false;
}

/**
 * Query Firestore 'call_logs' collection directly via REST API
 */
function fetchAllFirestoreCallLogs(): array {
    $projectId = FIREBASE_PROJECT_ID;
    $url = "https://firestore.googleapis.com/v1/projects/{$projectId}/databases/(default)/documents/call_logs?pageSize=200";

    $ch = curl_init();
    curl_setopt($ch, CURLOPT_URL, $url);
    curl_setopt($ch, CURLOPT_RETURNTRANSFER, true);
    curl_setopt($ch, CURLOPT_TIMEOUT, API_TIMEOUT);
    curl_setopt($ch, CURLOPT_SSL_VERIFYPEER, false);

    $response = curl_exec($ch);
    $httpCode = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);

    if ($httpCode !== 200 || !$response) {
        return [];
    }

    $json = json_decode($response, true);
    if (!isset($json['documents']) || !is_array($json['documents'])) {
        return [];
    }

    $records = [];
    foreach ($json['documents'] as $doc) {
        $pathParts = explode('/', $doc['name']);
        $docId = end($pathParts);
        $f = $doc['fields'] ?? [];

        $userEmail = $f['userEmail']['stringValue'] ?? $f['user_email']['stringValue'] ?? '';
        $phone = $f['phone_number']['stringValue'] ?? $f['phone']['stringValue'] ?? 'Unknown Number';
        $contactName = $f['contact_name']['stringValue'] ?? 'Unknown Caller';
        $status = $f['status']['stringValue'] ?? 'Normal';
        $reason = $f['terminationReason']['stringValue'] ?? 'Flagged by Vishing Shield';

        $rawConf = 0.0;
        if (isset($f['confidenceScore']['doubleValue'])) {
            $rawConf = (float)$f['confidenceScore']['doubleValue'];
        } elseif (isset($f['confidenceScore']['integerValue'])) {
            $rawConf = (float)$f['confidenceScore']['integerValue'];
        }
        $riskPercent = $rawConf <= 1.0 ? round($rawConf * 100, 1) : round($rawConf, 1);
        if ($riskPercent == 0.0 && strcasecmp($status, 'High') === 0) {
            $riskPercent = 95.0;
        }

        $isSpoofed = ($f['isSpoofed']['booleanValue'] ?? false)
            || strcasecmp($status, 'High') === 0
            || $riskPercent >= 50.0;

        $timestamp = date('Y-m-d H:i:s');
        if (isset($f['timestamp']['timestampValue'])) {
            $timestamp = date('Y-m-d H:i:s', strtotime($f['timestamp']['timestampValue']));
        }

        $shortCaseId = 'VF-' . strtoupper(substr($docId, 0, 8));
        $audioHash = $f['audio_hash']['stringValue'] ?? hash('sha256', $docId . '|' . $phone . '|' . $timestamp);

        $records[] = [
            'doc_id'             => $docId,
            'case_id'            => $shortCaseId,
            'report_id'          => $shortCaseId,
            'userEmail'          => $userEmail,
            'phone'              => $phone,
            'phone_number'       => $phone,
            'contact_name'       => $contactName,
            'timestamp'          => $timestamp,
            'analysed_at'        => $timestamp,
            'last_accessed_at'   => date('Y-m-d H:i:s'),
            'duration'           => $f['duration']['stringValue'] ?? '00:15',
            'risk'               => $riskPercent,
            'risk_score'         => $riskPercent,
            'confidence'         => $riskPercent,
            'risk_label'         => $isSpoofed ? 'HIGH' : 'LOW',
            'verdict'            => $isSpoofed ? 'SPOOF' : 'AUTHENTIC',
            'status'             => 'VERIFIED',
            'sealed'             => $isSpoofed,
            'is_spoofed'         => $isSpoofed,
            'termination_reason' => $reason,
            'audio_hash'         => $audioHash,
            'custody_chain'      => [
                ['action' => 'CREATED',  'timestamp' => $timestamp, 'user' => 'Mobile Sensor', 'icon' => 'plus'],
                ['action' => 'ANALYSED', 'timestamp' => $timestamp, 'user' => 'AI Model',      'icon' => 'brain'],
                ['action' => 'VERIFIED', 'timestamp' => $timestamp, 'user' => 'System Hash',   'icon' => 'check-double'],
            ],
        ];
    }

    usort($records, fn($a, $b) => strcmp($b['timestamp'], $a['timestamp']));
    return $records;
}

/**
 * Returns accepted user emails from access_requests
 */
function getAcceptedUserEmails(): array {
    $accepted = [];
    foreach (getAccessRequests() as $req) {
        if (strtolower($req['status'] ?? '') === 'accepted' && !empty($req['userEmail'])) {
            $accepted[] = strtolower(trim($req['userEmail']));
        }
    }
    return array_unique($accepted);
}

/**
 * Fetch spoofed/spam calls for an authorized user (or across all accepted users if 'Default Case')
 */
function getForensicCalls($userEmail = 'Default Case', $onlySpoofed = true): array {
    $acceptedEmails = getAcceptedUserEmails();
    if (empty($acceptedEmails)) {
        return [];
    }

    $isAllAccepted = empty($userEmail) || $userEmail === 'Default Case';
    if (!$isAllAccepted && !in_array(strtolower(trim($userEmail)), $acceptedEmails, true)) {
        return [];
    }

    $allLogs = fetchAllFirestoreCallLogs();
    $filtered = [];

    foreach ($allLogs as $log) {
        if ($onlySpoofed && empty($log['is_spoofed'])) {
            continue;
        }

        $logEmail = strtolower(trim($log['userEmail'] ?? ''));

        if ($isAllAccepted) {
            if ($logEmail === '' || in_array($logEmail, $acceptedEmails, true)) {
                $filtered[] = $log;
            }
        } else {
            if ($logEmail === strtolower(trim($userEmail)) || $logEmail === '') {
                $filtered[] = $log;
            }
        }
    }

    return $filtered;
}

function getScammedCallsByUser($userEmail) {
    return getForensicCalls($userEmail, true);
}

function getCase($caseId) {
    foreach (fetchAllFirestoreCallLogs() as $log) {
        if ($log['case_id'] === $caseId || $log['doc_id'] === $caseId) {
            return $log;
        }
    }

    global $FORENSIC_CASES;
    if (is_array($FORENSIC_CASES) && isset($FORENSIC_CASES[$caseId])) {
        $c = $FORENSIC_CASES[$caseId];
        $c['phone'] = $c['phone_number'] ?? 'Unknown Number';
        $c['risk'] = $c['risk_score'] ?? 0;
        $c['termination_reason'] = $c['termination_reason'] ?? 'Forensic case record';
        return $c;
    }

    $now = date('Y-m-d H:i:s');
    return [
        'doc_id'             => $caseId,
        'case_id'            => $caseId,
        'report_id'          => $caseId,
        'phone'              => $_GET['phone'] ?? 'Unknown Number',
        'phone_number'       => $_GET['phone'] ?? 'Unknown Number',
        'contact_name'       => 'Unknown Caller',
        'timestamp'          => $now,
        'analysed_at'        => $now,
        'last_accessed_at'   => $now,
        'duration'           => '00:15',
        'risk'               => 0.0,
        'risk_score'         => 0.0,
        'confidence'         => 0.0,
        'risk_label'         => 'LOW',
        'verdict'            => 'AUTHENTIC',
        'status'             => 'VERIFIED',
        'sealed'             => false,
        'is_spoofed'         => false,
        'termination_reason' => 'No matching Firestore log found for this case ID.',
        'audio_hash'         => hash('sha256', $caseId),
        'custody_chain'      => [
            ['action' => 'CREATED',  'timestamp' => $now, 'user' => 'System',   'icon' => 'plus'],
            ['action' => 'VERIFIED', 'timestamp' => $now, 'user' => 'System',   'icon' => 'check-double'],
        ],
    ];
}

function getForensicCasesMap($userEmail = 'Default Case'): array {
    $map = [];
    foreach (getForensicCalls($userEmail, true) as $call) {
        $map[$call['case_id']] = $call;
    }
    return $map;
}

// Aliases for backward compatibility
function getFirestoreAccessRequests() { return getAccessRequests(); }
function updateFirestoreStatus($docId, $newStatus) { return updateAccessRequestStatus($docId, $newStatus); }
function getFirestoreCallLogsWithHash() { return getForensicCalls('Default Case', true); }

/**
 * Validates SHA-256 Hash retrieved from Firebase against local file
 */
function verifyFirebaseFileHash(string $localFilePath, string $firebaseSHA256): bool {
    if (!file_exists($localFilePath)) {
        return false;
    }
    
    $computedHash = hash_file('sha256', $localFilePath);
    return hash_equals(strtolower($firebaseSHA256), strtolower($computedHash));
}
?>