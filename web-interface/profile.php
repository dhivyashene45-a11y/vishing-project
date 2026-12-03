<?php
// profile.php - User Profile
session_start();

// Check if user is logged in
if (!isset($_SESSION['user_id'])) {
    header('Location: login.php');
    exit;
}

$isEdit = isset($_GET['edit']);

// Mock user data
$user = [
    'id' => 1,
    'username' => 'admin',
    'email' => 'admin@vishing.com',
    'phone' => '+60123456789',
    'role' => 'Administrator',
    'mfa_enabled' => true,
    'joined' => '2026-01-15',
    'last_login' => '2026-09-07 14:30:22'
];

// Handle profile update
if ($_SERVER['REQUEST_METHOD'] === 'POST' && $isEdit) {
    // In production, update database here
    $success = true;
    $message = 'Profile updated successfully!';
}
?>
<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Profile - Vishing Shield</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap" rel="stylesheet">
    <style>
        * { font-family: 'Inter', sans-serif; }
        body { background: #0a0d14; }
    </style>
</head>
<body class="text-slate-100">

    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 p-8">
            <div class="max-w-2xl mx-auto">
                <!-- Header -->
                <div class="flex items-center justify-between mb-8">
                    <div>
                        <h1 class="text-2xl font-bold text-slate-100">👤 <?php echo $isEdit ? 'Edit Profile' : 'My Profile'; ?></h1>
                        <p class="text-sm text-slate-400">Manage your account information</p>
                    </div>
                    <?php if (!$isEdit): ?>
                    <a href="profile.php?edit=1" class="px-4 py-2 bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 rounded-xl text-sm font-semibold hover:bg-indigo-600/30 transition">
                        <i class="fa-regular fa-pen-to-square mr-2"></i>Edit Profile
                    </a>
                    <?php endif; ?>
                </div>

                <?php if (isset($success)): ?>
                <div class="mb-6 p-4 bg-emerald-500/10 border border-emerald-500/30 rounded-xl text-emerald-400">
                    <i class="fa-solid fa-check-circle mr-2"></i><?php echo $message; ?>
                </div>
                <?php endif; ?>

                <!-- Profile Card -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 p-6 shadow-2xl">
                    <?php if ($isEdit): ?>
                    <!-- Edit Form -->
                    <form method="POST" class="space-y-4">
                        <div>
                            <label class="text-sm text-slate-400 font-medium">Username</label>
                            <input type="text" name="username" value="<?php echo $user['username']; ?>" 
                                   class="w-full mt-1 bg-[#0d111c] border border-slate-800 rounded-xl px-4 py-3 text-slate-200 focus:border-indigo-500 focus:outline-none transition">
                        </div>
                        <div>
                            <label class="text-sm text-slate-400 font-medium">Email</label>
                            <input type="email" name="email" value="<?php echo $user['email']; ?>" 
                                   class="w-full mt-1 bg-[#0d111c] border border-slate-800 rounded-xl px-4 py-3 text-slate-200 focus:border-indigo-500 focus:outline-none transition">
                        </div>
                        <div>
                            <label class="text-sm text-slate-400 font-medium">Phone Number</label>
                            <input type="tel" name="phone" value="<?php echo $user['phone']; ?>" 
                                   class="w-full mt-1 bg-[#0d111c] border border-slate-800 rounded-xl px-4 py-3 text-slate-200 focus:border-indigo-500 focus:outline-none transition">
                        </div>
                        <div>
                            <label class="text-sm text-slate-400 font-medium">New Password</label>
                            <input type="password" name="password" placeholder="Leave blank to keep current" 
                                   class="w-full mt-1 bg-[#0d111c] border border-slate-800 rounded-xl px-4 py-3 text-slate-200 focus:border-indigo-500 focus:outline-none transition">
                        </div>
                        <div>
                            <label class="text-sm text-slate-400 font-medium">Confirm Password</label>
                            <input type="password" name="confirm_password" placeholder="Confirm new password" 
                                   class="w-full mt-1 bg-[#0d111c] border border-slate-800 rounded-xl px-4 py-3 text-slate-200 focus:border-indigo-500 focus:outline-none transition">
                        </div>
                        <div class="flex items-center gap-3 pt-4">
                            <button type="submit" class="px-6 py-2.5 bg-indigo-600 text-white rounded-xl text-sm font-semibold hover:bg-indigo-700 transition">
                                <i class="fa-regular fa-floppy-disk mr-2"></i>Save Changes
                            </button>
                            <a href="profile.php" class="px-6 py-2.5 border border-slate-700 rounded-xl text-sm text-slate-400 hover:bg-slate-800/50 transition">
                                Cancel
                            </a>
                        </div>
                    </form>
                    <?php else: ?>
                    <!-- View Profile -->
                    <div class="flex items-center gap-6 mb-6">
                        <div class="w-20 h-20 rounded-full bg-gradient-to-tr from-indigo-600 to-indigo-400 flex items-center justify-center text-3xl font-bold text-white">
                            <?php echo strtoupper(substr($user['username'], 0, 2)); ?>
                        </div>
                        <div>
                            <h2 class="text-xl font-bold text-slate-100"><?php echo $user['username']; ?></h2>
                            <p class="text-slate-400"><?php echo $user['role']; ?></p>
                        </div>
                    </div>

                    <div class="space-y-3">
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-slate-400">Email</span>
                            <span class="text-slate-200 font-mono"><?php echo $user['email']; ?></span>
                        </div>
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-slate-400">Phone</span>
                            <span class="text-slate-200 font-mono"><?php echo $user['phone']; ?></span>
                        </div>
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-slate-400">MFA Status</span>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg <?php echo $user['mfa_enabled'] ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/30' : 'bg-amber-500/10 text-amber-400 border border-amber-500/30'; ?>">
                                <?php echo $user['mfa_enabled'] ? '✅ Enabled' : '⚠️ Disabled'; ?>
                            </span>
                        </div>
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-slate-400">Joined</span>
                            <span class="text-slate-200"><?php echo $user['joined']; ?></span>
                        </div>
                        <div class="flex justify-between py-3">
                            <span class="text-slate-400">Last Login</span>
                            <span class="text-slate-200"><?php echo $user['last_login']; ?></span>
                        </div>
                    </div>
                    <?php endif; ?>
                </div>
            </div>
        </main>
    </div>
<script src="alert_toast.js"></script>
</body>
</html>