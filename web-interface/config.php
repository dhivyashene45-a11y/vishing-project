<?php
// web-interface/config.php
require_once __DIR__ . '/time.php';

// php -S serves one request at a time on Windows: no page may hang. Every backend call below has a
// connect and a total timeout; this caps a whole request (exports wait up to 60 s for the backend).
set_time_limit(90);

if (session_status() === PHP_SESSION_NONE) {
    session_set_cookie_params(['httponly' => true, 'samesite' => 'Lax']);
    session_start();
}

// =========================================================================
// CONFIGURATION
// =========================================================================
define('BACKEND_API_URL', getenv('VS_BACKEND_URL') ?: 'http://localhost:8000'); // FastAPI backend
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
/** POST JSON to a login endpoint (no session token yet). Returns [HTTP status, decoded body]. */
function loginRequest(string $path, array $payload): array {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/' . $path);
    curl_setopt_array($ch, [
        CURLOPT_POST           => true,
        CURLOPT_POSTFIELDS     => json_encode($payload),
        CURLOPT_HTTPHEADER     => ['Content-Type: application/json'],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT        => 30,      // the email step waits for the mail server
    ]);
    $body = curl_exec($ch);
    $status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    return [$status, is_string($body) ? json_decode($body, true) : null];
}

/**
 * Result of a login step:
 *   ok => true                    logged in (email, idToken, expiresIn)
 *   ok => false, challenge => ... password accepted, an emailed code is needed (INVESTIGATOR_MFA=email)
 *   ok => false, message => ...   refused
 */
function loginResult(int $status, ?array $json): array {
    if ($status === 200 && !empty($json['idToken'])) {
        return ['ok' => true, 'email' => $json['email'], 'idToken' => $json['idToken'],
                'expiresIn' => (int)$json['expiresIn']];
    }
    if ($status === 200 && ($json['mfa'] ?? '') === 'email' && !empty($json['challenge'])) {
        return ['ok' => false, 'challenge' => (string)$json['challenge'],
                'sentTo' => (string)($json['sentTo'] ?? ''), 'expiresIn' => (int)($json['expiresIn'] ?? 300)];
    }
    if ($status === 0) {
        return ['ok' => false, 'message' => 'Login server is not reachable. Start the backend and try again.'];
    }
    if (!empty($json['detail']) && is_string($json['detail']) && in_array($status, [400, 401, 403, 429, 502, 503], true)) {
        return ['ok' => false, 'message' => $json['detail']];
    }
    if ($status === 503) {
        return ['ok' => false, 'message' => 'Investigator login is not ready on the backend (see backend/.env.example).'];
    }
    return ['ok' => false, 'message' => 'Invalid credentials or unauthorized investigator account.'];
}

function investigatorLogin(string $email, string $password, string $code = ''): array {
    [$status, $json] = loginRequest('investigator/login', ['email' => $email, 'password' => $password, 'code' => $code]);
    return loginResult($status, $json);
}

/** Second step of INVESTIGATOR_MFA=email. */
function investigatorEmailCode(string $challenge, string $code): array {
    [$status, $json] = loginRequest('investigator/login/email-code', ['challenge' => $challenge, 'code' => $code]);
    return loginResult($status, $json);
}

/** off, totp or email (which second factor the login page asks for); totp if the backend is unreachable. */
function investigatorMfaMode(): string {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/mfa-mode');
    curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_CONNECTTIMEOUT => 3, CURLOPT_TIMEOUT => 5]);
    $body = curl_exec($ch);
    $json = is_string($body) ? json_decode($body, true) : null;
    $mode = is_array($json) ? ($json['mode'] ?? '') : '';
    return in_array($mode, ['off', 'totp', 'email'], true) ? $mode : 'totp';
}

// =========================================================================
// DATA: everything comes from the backend. Nothing is read from Firestore here,
// and nothing is filled in when a value is missing.
// =========================================================================

/** The "Include test data" switch (sidebar). On by default; off sends include_test=false. */
function includeTestData(): bool {
    return ($_SESSION['include_test'] ?? true) !== false;
}

/** Adds include_test=false to a backend path when test data is switched off. */
function withTestFilter(string $path): string {
    return includeTestData() ? $path : $path . (str_contains($path, '?') ? '&' : '?') . 'include_test=false';
}

/** The sidebar's Refresh button adds ?refresh=1 to the page: the backend then skips its 30 s cache. */
function withRefresh(string $method, string $path): string {
    if ($method !== 'GET' || !isset($_GET['refresh'])) {
        return $path;
    }
    return $path . (str_contains($path, '?') ? '&' : '?') . 'fresh=true';
}

/**
 * Dashboard speed: one entry per backend call made for this page. The backend's Server-Timing
 * header splits its time into Firestore and Firebase Auth (backend/app/core/timing.py).
 */
function recordTiming(string $method, string $path, $ch, string $serverTiming): void {
    $parts = [];
    foreach (explode(',', $serverTiming) as $p) {
        if (preg_match('/^\s*(\w+);dur=([\d.]+)(?:;desc="(\d+)")?/', $p, $m)) {
            $parts[$m[1]] = (float)$m[2];
            if (isset($m[3])) $parts[$m[1] . '_n'] = (int)$m[3];
        }
    }
    $GLOBALS['vs_timing'][] = ['call' => "$method $path",
        'total_ms' => round(curl_getinfo($ch, CURLINFO_TOTAL_TIME) * 1000, 1)] + $parts;
}

/** Page time split into PHP, backend, Firestore and Auth; shown small at the bottom of each page. */
function pageTiming(): array {
    $calls = $GLOBALS['vs_timing'] ?? [];
    $sum = fn($k) => round(array_sum(array_column($calls, $k)), 1);
    $page = round((microtime(true) - $_SERVER['REQUEST_TIME_FLOAT']) * 1000, 1);
    $curl = $sum('total_ms');
    return ['page_ms' => $page, 'php_ms' => round($page - $curl, 1), 'backend_calls' => count($calls),
            'curl_ms' => $curl, 'backend_ms' => $sum('app'), 'firestore_ms' => $sum('firestore'),
            'firestore_n' => (int)$sum('firestore_n'), 'auth_ms' => $sum('auth'), 'auth_n' => (int)$sum('auth_n'),
            'calls' => $calls];
}

/** Calls the backend as the logged-in investigator. Returns null on any error. */
function backendRequest(string $method, string $path, ?array $body = null): ?array {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/' . withRefresh($method, withTestFilter($path)));
    $headers = ['Authorization: Bearer ' . ($_SESSION['investigator_id_token'] ?? '')];
    $options = [
        CURLOPT_CUSTOMREQUEST  => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT        => 20,
    ];
    if ($body !== null) {
        $headers[] = 'Content-Type: application/json';
        $options[CURLOPT_POSTFIELDS] = json_encode($body);
    }
    $options[CURLOPT_HTTPHEADER] = $headers;
    $serverTiming = '';
    $options[CURLOPT_HEADERFUNCTION] = function ($ch, $line) use (&$serverTiming) {
        if (stripos($line, 'Server-Timing:') === 0) $serverTiming = trim(substr($line, 14));
        return strlen($line);
    };
    curl_setopt_array($ch, $options);
    $response = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    recordTiming($method, $path, $ch, $serverTiming);
    $json = is_string($response) ? json_decode($response, true) : null;
    if ($code !== 200 || !is_array($json)) {
        $detail = is_array($json) && is_string($json['detail'] ?? null) ? $json['detail'] : '';
        $GLOBALS['backend_error'] = $code === 0
            ? 'The backend is not reachable, so no data can be shown.'
            : ($detail ?: "The backend refused the request (HTTP $code), so no data can be shown.");
        if ($code === 401) {                       // session ended (e.g. backend restart): log in again
            unset($_SESSION['investigator_logged_in']);
        }
        return null;
    }
    return $json;
}

/**
 * Passes a file from the backend (PDF report, ZIP export) to the browser, with its SHA-256 header.
 * Returns false (and sets backend_error) if the backend refused.
 */
function backendDownload(string $method, string $path): bool {
    $ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/' . withTestFilter($path));
    $headers = [];
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST  => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT        => 60,
        CURLOPT_HTTPHEADER     => ['Authorization: Bearer ' . ($_SESSION['investigator_id_token'] ?? '')],
        CURLOPT_HEADERFUNCTION => function ($ch, $line) use (&$headers) {
            $parts = explode(':', $line, 2);
            if (count($parts) === 2) $headers[strtolower(trim($parts[0]))] = trim($parts[1]);
            return strlen($line);
        },
    ]);
    $body = curl_exec($ch);
    $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
    if ($code !== 200 || !is_string($body)) {
        $json = is_string($body) ? json_decode($body, true) : null;
        $GLOBALS['backend_error'] = $code === 0 ? 'The backend is not reachable.'
            : ($json['detail'] ?? "The backend refused the request (HTTP $code).");
        return false;
    }
    foreach (['content-type', 'content-disposition', 'x-report-sha256', 'x-report-content-sha256', 'x-export-sha256'] as $h) {
        if (isset($headers[$h])) header(ucwords($h, '-') . ': ' . $headers[$h]);
    }
    header('Content-Length: ' . strlen($body));
    echo $body;
    return true;
}

/** The last error text from the backend, for a message on the page. */
function backendError(): string {
    return (string)($GLOBALS['backend_error'] ?? '');
}

function e($v): string {
    return htmlspecialchars((string)$v, ENT_QUOTES, 'UTF-8');
}

function verdictText(array $c): string {
    return $c['call_verdict'] ?? null ?: $c['verdict'];
}

function showRisk($risk): string {
    return $risk === null ? '—' : $risk . '%';
}

/** ' (verified number)' / ' (not verified)' for in-app calls, '' for SIM calls. */
function numberBadge(array $c): string {
    if (($c['channel'] ?? '') !== 'voip' || !array_key_exists('number_verified', $c) || $c['number_verified'] === null) return '';
    return $c['number_verified'] ? ' (verified number)' : ' (not verified)';
}

/** Hides most of a number (used for calls that were not flagged). */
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
