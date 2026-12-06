<?php
// web-interface/login.php - password (Firebase Auth) + a second step chosen by INVESTIGATOR_MFA
// in backend/.env: totp (authenticator app code) or email (code emailed to INVESTIGATOR_EMAIL).
// Everything is checked by the backend; no password, code or secret is stored here. In email
// mode only the backend's signed, 5-minute challenge is kept in the session between the steps.
ini_set('display_errors', '0');
require_once 'config.php';

$email = filter_var(trim($_POST['email'] ?? ''), FILTER_SANITIZE_EMAIL);
$password = (string)($_POST['password'] ?? '');
$code = preg_replace('/\D/', '', (string)($_POST['code'] ?? ''));
$step = (string)($_POST['step'] ?? '');
$isPost = $_SERVER['REQUEST_METHOD'] === 'POST';
$error = '';
$notice = '';

function finishLogin(array $login): void {
    unset($_SESSION['login_challenge']);
    session_regenerate_id(true);
    $_SESSION['investigator_logged_in'] = true;
    $_SESSION['investigator_email'] = $login['email'];
    $_SESSION['investigator_id_token'] = $login['idToken'];
    $_SESSION['investigator_token_expires'] = time() + $login['expiresIn'] - 60;
    header('Location: index.php');
    exit;
}

$pending = $_SESSION['login_challenge'] ?? null;
if ($pending && time() >= $pending['expires']) {
    unset($_SESSION['login_challenge']);
    $pending = null;
    if ($isPost && $step === 'code') {
        $error = 'The code has expired. Log in again for a new code.';
    }
}

if ($isPost && $step === 'restart') {
    unset($_SESSION['login_challenge']);
    $pending = null;
} elseif ($isPost && $step === 'code' && $pending) {
    if (strlen($code) !== 6) {
        $error = 'Enter the 6-digit code from the email.';
    } else {
        $login = investigatorEmailCode($pending['challenge'], $code);
        if ($login['ok']) {
            finishLogin($login);
        }
        $error = $login['message'] ?? 'The code was not accepted.';
        if (str_contains($error, 'Log in again')) {       // expired, replaced or too many tries
            unset($_SESSION['login_challenge']);
            $pending = null;
        }
    }
} elseif ($isPost && $step !== 'code') {
    if ($email === '' || $password === '') {
        $error = 'Enter your email and password.';
    } else {
        $login = investigatorLogin($email, $password, $code);
        if ($login['ok']) {
            finishLogin($login);
        } elseif (!empty($login['challenge'])) {
            $pending = ['challenge' => $login['challenge'], 'sentTo' => $login['sentTo'],
                        'expires' => time() + $login['expiresIn']];
            $_SESSION['login_challenge'] = $pending;
            $notice = 'A 6-digit code was sent to ' . $login['sentTo'] . '.';
        } else {
            $error = $login['message'];
        }
    }
}
$mode = $pending ? 'email' : investigatorMfaMode();
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Investigator Portal - Login</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; display: flex; min-height: 100vh; align-items: center; justify-content: center; }
        .login-card { background: #1e293b; padding: 40px; border-radius: 12px; border: 1px solid #334155; width: 100%; max-width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
        .login-card h2 { margin-top: 0; color: #38bdf8; text-align: center; }
        .form-group { margin-bottom: 20px; }
        label { display: block; margin-bottom: 6px; font-size: 14px; color: #94a3b8; }
        input { width: 100%; padding: 12px; background: #0f172a; border: 1px solid #334155; border-radius: 6px; color: #fff; box-sizing: border-box; font-size: 15px; }
        input.code { letter-spacing: 6px; font-family: Consolas, monospace; font-size: 20px; text-align: center; }
        .btn-submit { width: 100%; padding: 12px; background: #0284c7; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-weight: bold; font-size: 16px; }
        .btn-submit:hover { background: #0369a1; }
        .btn-link { width: 100%; background: none; border: none; color: #94a3b8; cursor: pointer; font-size: 13px; text-decoration: underline; }
        .error-msg { background: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 20px; border: 1px solid #991b1b; }
        .notice-msg { background: #064e3b; color: #a7f3d0; padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 20px; border: 1px solid #065f46; }
        .hint { font-size: 12px; color: #64748b; margin-top: 6px; }
    </style>
</head>
<body>
<div class="login-card">
    <h2>Vishing Shield Forensics</h2>
    <p style="text-align:center; color:#94a3b8; font-size:13px; margin-bottom:24px;">Digital Forensics Investigator Portal</p>
    <?php if ($error): ?>
        <div class="error-msg"><?= e($error) ?></div>
    <?php endif; ?>
    <?php if ($notice): ?>
        <div class="notice-msg"><?= e($notice) ?></div>
    <?php endif; ?>

    <?php if ($pending): ?>
    <form method="POST" action="login.php" autocomplete="off">
        <input type="hidden" name="step" value="code">
        <div class="form-group">
            <label for="code">Code from the email</label>
            <input class="code" type="text" id="code" name="code" inputmode="numeric" pattern="[0-9 ]{6,7}" maxlength="7" placeholder="000000" autocomplete="one-time-code" required autofocus>
            <p class="hint">Sent to <?= e($pending['sentTo']) ?>. Valid for 5 minutes, at most 5 tries.</p>
        </div>
        <button type="submit" class="btn-submit">Verify code</button>
    </form>
    <form method="POST" action="login.php" style="margin-top:12px;">
        <input type="hidden" name="step" value="restart">
        <button type="submit" class="btn-link">Start again</button>
    </form>
    <?php else: ?>
    <form method="POST" action="login.php" autocomplete="off">
        <input type="hidden" name="step" value="password">
        <div class="form-group">
            <label for="email">Investigator email</label>
            <input type="email" id="email" name="email" value="<?= e($email) ?>" required autocomplete="username">
        </div>
        <div class="form-group">
            <label for="password">Password</label>
            <input type="password" id="password" name="password" required autocomplete="current-password">
        </div>
        <?php if ($mode === 'totp'): ?>
        <div class="form-group">
            <label for="code">Authenticator code</label>
            <input class="code" type="text" id="code" name="code" inputmode="numeric" pattern="[0-9 ]{6,7}" maxlength="7" placeholder="000000" autocomplete="one-time-code">
            <p class="hint">6 digits from your authenticator app (two-step login).</p>
        </div>
        <?php elseif ($mode === 'email'): ?>
        <p class="hint" style="margin-top:-8px; margin-bottom:20px;">Two-step login: after the password, a 6-digit code is emailed to the investigator mailbox.</p>
        <?php endif; ?>
        <button type="submit" class="btn-submit"><?= $mode === 'email' ? 'Continue' : 'Log in' ?></button>
    </form>
    <?php endif; ?>
</div>
</body>
</html>
