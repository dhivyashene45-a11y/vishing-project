<?php
// web-interface/login.php - password (Firebase Auth) + 6-digit authenticator code (TOTP).
// Both are checked by the backend; no password or secret is stored here.
ini_set('display_errors', '0');
require_once 'config.php';

$email = filter_var(trim($_POST['email'] ?? ''), FILTER_SANITIZE_EMAIL);
$password = (string)($_POST['password'] ?? '');
$code = preg_replace('/\D/', '', (string)($_POST['code'] ?? ''));
$error = '';

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if ($email === '' || $password === '') {
        $error = 'Enter your email and password.';
    } else {
        $login = investigatorLogin($email, $password, $code);
        if ($login['ok']) {
            session_regenerate_id(true);
            $_SESSION['investigator_logged_in'] = true;
            $_SESSION['investigator_email'] = $login['email'];
            $_SESSION['investigator_id_token'] = $login['idToken'];
            $_SESSION['investigator_token_expires'] = time() + $login['expiresIn'] - 60;
            header('Location: index.php');
            exit;
        }
        $error = $login['message'];
    }
}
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
        .error-msg { background: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 20px; border: 1px solid #991b1b; }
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
    <form method="POST" action="login.php" autocomplete="off">
        <div class="form-group">
            <label for="email">Investigator email</label>
            <input type="email" id="email" name="email" value="<?= e($email) ?>" required autocomplete="username">
        </div>
        <div class="form-group">
            <label for="password">Password</label>
            <input type="password" id="password" name="password" required autocomplete="current-password">
        </div>
        <div class="form-group">
            <label for="code">Authenticator code</label>
            <input class="code" type="text" id="code" name="code" inputmode="numeric" pattern="[0-9 ]{6,7}" maxlength="7" placeholder="000000" autocomplete="one-time-code">
            <p class="hint">6 digits from your authenticator app (two-step login).</p>
        </div>
        <button type="submit" class="btn-submit">Log in</button>
    </form>
</div>
</body>
</html>
