<?php
// Server-Sent Events for live.js: passes the backend's /investigator/events stream through, so the
// investigator's ID token stays in the PHP session and never reaches the browser's JavaScript.
// The events say only which collection changed; the page then reloads itself the normal way.
ini_set('zlib.output_compression', '0');
require_once 'config.php';

if (($_SESSION['investigator_logged_in'] ?? false) !== true
    || time() >= ($_SESSION['investigator_token_expires'] ?? 0)) {
    http_response_code(401);
    exit;
}
$token = $_SESSION['investigator_id_token'] ?? '';
// Release the session lock at once: this request stays open for minutes, and the investigator's
// other pages (same session) must not wait for it.
session_write_close();

set_time_limit(0);
header('Content-Type: text/event-stream');
header('Cache-Control: no-cache');
header('X-Accel-Buffering: no');
while (ob_get_level() > 0) {
    ob_end_flush();
}

$status = 0;
$ch = curl_init(BACKEND_API_URL . '/api/v1/investigator/events');
curl_setopt_array($ch, [
    CURLOPT_HTTPHEADER     => ['Authorization: Bearer ' . $token, 'Accept: text/event-stream'],
    CURLOPT_CONNECTTIMEOUT => 5,
    CURLOPT_TIMEOUT        => 0,
    CURLOPT_HEADERFUNCTION => function ($ch, $line) use (&$status) {
        if (preg_match('#^HTTP/\S+\s+(\d{3})#', $line, $m)) $status = (int)$m[1];
        return strlen($line);
    },
    CURLOPT_WRITEFUNCTION  => function ($ch, $data) use (&$status) {
        if ($status !== 200) return strlen($data);      // an error body is not an event stream
        echo $data;
        flush();
        return connection_aborted() ? 0 : strlen($data); // browser tab closed: stop
    },
]);
curl_exec($ch);
curl_close($ch);
if ($status !== 200) {
    // live.js switches to the 60 s refresh while the stream is down
    echo "retry: 30000\nevent: down\ndata: " . json_encode(['status' => $status]) . "\n\n";
    flush();
}
