<?php
// web-interface/config.php
require_once __DIR__ . '/time.php';

if (session_status() === PHP_SESSION_NONE) {
    session_set_cookie_params(['httponly' => true, 'samesite' => 'Lax']);
    session_start();
}

// =========================================================================
// CONFIGURATION
// =========================================================================
define('BACKEND_API_URL', 'http://localhost:8000'); // Pointed to FastAPI (Port 8000)
define('BACKEND_WS_URL', 'ws://localhost:8000');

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

// =========================================================================
// DATA: everything comes from the backend. Nothing is read from Firestore here,
// and nothing is filled in when a value is missing.
// =========================================================================

/** Calls the backend as the logged-in investigator. Returns null on any error. */
function backendRequest(string $method, string $path, ?array $body = null): ?array {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/' . $path);
    $headers = ['Authorization: Bearer ' . ($_SESSION['investigator_id_token'] ?? '')];
    $options = [
        CURLOPT_CUSTOMREQUEST  => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT        => 20,
    ];
    if ($body !== null) {
        $headers[] = 'Content-Type: application/json';
        $options[CURLOPT_POSTFIELDS] = json_encode($body);
    }
    $options[CURLOPT_HTTPHEADER] = $headers;
    curl_setopt_array($ch, $options);
    $response = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    $json = is_string($response) ? json_decode($response, true) : null;
    if ($code !== 200 || !is_array($json)) {
        $GLOBALS['backend_error'] = $code === 0
            ? 'The backend is not reachable, so no data can be shown.'
            : "The backend refused the request (HTTP $code), so no data can be shown.";
        return null;
    }
    return $json;
}

function showRisk($risk): string {
    return $risk === null ? '—' : $risk . '%';
}

function showHash(?string $hash): string {
    return $hash ?: 'No hash';
}

function verdictClass(string $verdict): string {
    return $verdict === 'SPOOF' ? 'text-red-400' : ($verdict === 'AUTHENTIC' ? 'text-emerald-400' : 'text-slate-400');
}

/** Hides most of a number (used for calls that were not flagged). */
/** ' (verified number)' / ' (not verified)' for in-app calls, '' for SIM calls. */
function numberBadge(array $c): string {
    if (($c['channel'] ?? '') !== 'voip' || !array_key_exists('number_verified', $c) || $c['number_verified'] === null) return '';
    return $c['number_verified'] ? ' (verified number)' : ' (not verified)';
}

function maskNumber(string $phone): string {
    $len = strlen($phone);
    return $len <= 6 ? str_repeat('*', $len) : substr($phone, 0, 4) . str_repeat('*', $len - 6) . substr($phone, -2);
}

/** Users who switched sharing on, with the investigator's decision. */
function getAccessRequests(): array {
    static $cache = null;
    if ($cache === null) {
        $cache = [];
        foreach (backendRequest('GET', 'requests') ?? [] as $r) {
            $r['id'] = $r['doc_id'];
            $r['requestedAt'] = showTime($r['requestedAt'] ?? null);
            $r['realCalls'] = $r['totalCalls'] - $r['spoofedCalls'];
            $cache[] = $r;
        }
    }
    return $cache;
}

function updateAccessRequestStatus($uid, $status): bool {
    return backendRequest('POST', 'requests/' . rawurlencode($uid) . '/decision', ['status' => $status]) !== null;
}

function getAcceptedUserEmails(): array {
    $accepted = array_filter(getAccessRequests(), fn($r) => $r['status'] === 'accepted');
    return array_values(array_map(fn($r) => strtolower($r['userEmail']), $accepted));
}

function isCaseAuthorized($email): bool {
    return in_array(strtolower(trim((string)$email)), getAcceptedUserEmails(), true);
}

/** Calls of users who granted access. 'All users' = every accepted user. */
function getForensicCalls($userEmail = 'All users', $onlySpoofed = true): array {
    static $cache = null;
    $cache ??= backendRequest('GET', 'calls') ?? [];
    $calls = [];
    foreach ($cache as $c) {
        if ($onlySpoofed && !$c['is_spoofed']) continue;
        if ($userEmail && $userEmail !== 'All users' && strcasecmp($c['userEmail'], $userEmail) !== 0) continue;
        $c['phone_number'] = $c['phone'];
        $c['timestamp_utc'] = $c['timestamp'];
        $c['timestamp'] = showTime($c['timestamp']);
        $calls[] = $c;
    }
    return $calls;
}

function getForensicCasesMap($userEmail = 'All users'): array {
    return array_column(getForensicCalls($userEmail, true), null, 'doc_id');
}

/** One authorized call, or null. */
function getCase($docId): ?array {
    foreach (getForensicCalls('All users', false) as $c) {
        if ($c['doc_id'] === $docId || $c['case_id'] === $docId) return $c;
    }
    return null;
}

/** Protects accept/reject buttons from being triggered by another website. */
function csrfField(): string {
    $_SESSION['csrf'] ??= bin2hex(random_bytes(16));
    return '<input type="hidden" name="csrf" value="' . $_SESSION['csrf'] . '">';
}

function csrfValid(): bool {
    return isset($_SESSION['csrf'], $_POST['csrf']) && hash_equals($_SESSION['csrf'], (string)$_POST['csrf']);
}

/** Handles the accept/reject buttons. Returns [message, type]. */
function handleDecision(): array {
    if ($_SERVER['REQUEST_METHOD'] !== 'POST' || !isset($_POST['action'], $_POST['doc_id'])) return ['', 'success'];
    if (!csrfValid()) return ['This form has expired. Please try again.', 'warning'];
    $status = $_POST['action'] === 'accept' ? 'accepted' : 'rejected';
    return updateAccessRequestStatus(trim($_POST['doc_id']), $status)
        ? ['Request ' . $status . '.', 'success']
        : ['Not saved. ' . ($GLOBALS['backend_error'] ?? ''), 'warning'];
}

/** Red box shown when the backend could not be read, so "no data" is never mistaken for "no calls". */
function backendNotice(): string {
    return empty($GLOBALS['backend_error']) ? '' :
        '<div class="m-6 p-4 rounded-xl border bg-red-500/10 border-red-500/30 text-red-400">'
        . htmlspecialchars($GLOBALS['backend_error']) . '</div>';
}
