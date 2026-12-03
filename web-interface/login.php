<?php
// web-interface/login.php
ini_set('display_errors', '0');
error_reporting(E_ALL);

ob_start();
require_once 'config.php';

// Detect if the incoming request is a JSON API request from Flutter or POST data
$is_api_request = (
    (!empty($_SERVER['HTTP_ACCEPT']) && strpos($_SERVER['HTTP_ACCEPT'], 'application/json') !== false) ||
    (!empty($_SERVER['CONTENT_TYPE']) && strpos($_SERVER['CONTENT_TYPE'], 'application/json') !== false) ||
    (isset($_POST['email']) && isset($_POST['password']) && !isset($_POST['web_login']))
);

// Read raw JSON input if sent via body (Flutter http.post)
$raw_input = file_get_contents('php://input');
$json_data = json_decode($raw_input, true);

$email = filter_var(trim($json_data['email'] ?? $_POST['email'] ?? ''), FILTER_SANITIZE_EMAIL);
$password = trim($json_data['password'] ?? $_POST['password'] ?? '');

$error = '';
$authenticated = false;
$login = [];

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (!empty($email) && !empty($password)) {
        // The backend checks the password with Firebase Auth, then checks that this
        // account is a listed investigator. No password is stored here.
        $login = investigatorLogin($email, $password);
        $authenticated = $login['ok'];
        if (!$authenticated) {
            $error = $login['message'];
        }
    }

    // --- API Response for Flutter Mobile App ---
    if ($is_api_request) {
        ob_end_clean();
        header('Content-Type: application/json; charset=utf-8');
        
        if ($authenticated) {
            echo json_encode([
                'success' => true,
                'message' => 'Login successful',
                'email' => $email
            ]);
        } else {
            echo json_encode([
                'success' => false,
                'message' => $error ?: 'Invalid email or password.'
            ]);
        }
        exit;
    }

    // --- Standard Session Handling for Web Interface ---
    if ($authenticated) {
        session_regenerate_id(true);
        $_SESSION['investigator_logged_in'] = true;
        $_SESSION['investigator_email'] = $login['email'];
        $_SESSION['investigator_id_token'] = $login['idToken'];
        $_SESSION['investigator_token_expires'] = time() + $login['expiresIn'] - 60;
        
        header('Location: index.php');
        ob_end_flush();
        exit;
    } else {
        $error = $error ?: 'Enter your email and password.';
    }
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Investigator Portal - Login</title>
    <style>
        body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; display: flex; height: 100vh; align-items: center; justify-content: center; }
        .login-card { background: #1e293b; padding: 40px; border-radius: 12px; border: 1px solid #334155; width: 100%; max-width: 400px; box-shadow: 0 10px 25px rgba(0,0,0,0.5); }
        .login-card h2 { margin-top: 0; color: #38bdf8; text-align: center; }
        .form-group { margin-bottom: 20px; }
        label { display: block; margin-bottom: 6px; font-size: 14px; color: #94a3b8; }
        input[type="email"], input[type="password"] { width: 100%; padding: 12px; background: #0f172a; border: 1px solid #334155; border-radius: 6px; color: #fff; box-sizing: border-box; }
        .btn-submit { width: 100%; padding: 12px; background: #0284c7; color: #fff; border: none; border-radius: 6px; cursor: pointer; font-weight: bold; font-size: 16px; }
        .btn-submit:hover { background: #0369a1; }
        .error-msg { background: #7f1d1d; color: #fca5a5; padding: 10px; border-radius: 6px; font-size: 13px; margin-bottom: 20px; border: 1px solid #991b1b; }
    </style>
</head>
<body>
<div class="login-card">
    <h2>Vishing Shield Forensics</h2>
    <p style="text-align:center; color:#94a3b8; font-size:13px; margin-bottom:24px;">Digital Forensics Investigator Portal</p>
    
    <?php if ($error): ?>
        <div class="error-msg"><?= htmlspecialchars($error) ?></div>
    <?php endif; ?>

    <form method="POST" action="login.php">
        <input type="hidden" name="web_login" value="1">
        <div class="form-group">
            <label>Investigator Email</label>
            <input type="email" name="email" value="<?= htmlspecialchars($email) ?>" required>
        </div>
        <div class="form-group">
            <label>Password</label>
            <input type="password" name="password" placeholder="••••••••" required>
        </div>
        <button type="submit" class="btn-submit">Authenticate</button>
    </form>
</div>
<script src="alert_toast.js"></script>
</body>
</html>