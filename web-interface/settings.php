<?php
// settings.php - System Configuration (Structured)
$page_title = 'Settings - Vishing Shield';
require_once 'config.php';
checkInvestigatorAuth();

$pending_notifications = $pending_notifications ?? [];

$saved = false;
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    // Handle setting update
    $saved = true;
}

include 'templates/header.php';
?>
<body class="text-slate-100">
    <div class="flex">
        <?php include 'templates/sidebar.php'; ?>

        <main class="ml-64 flex-1 min-h-screen">
            <header class="bg-[#0d111c]/80 backdrop-blur-md px-6 py-4 border-b border-slate-800/80 flex items-center justify-between sticky top-0 z-10">
                <div>
                    <h2 class="text-xl font-bold text-slate-100 tracking-tight font-sans">⚙️ System Configuration</h2>
                    <p class="text-xs text-slate-400 font-mono">Model parameters, thresholds, and integration settings</p>
                </div>
                <button class="px-4 py-2 bg-indigo-600 text-white rounded-xl text-sm font-semibold hover:bg-indigo-700 transition">
                    <i class="fa-solid fa-floppy-disk mr-2"></i>Save All
                </button>
            </header>

            <div class="p-6 max-w-4xl space-y-6">

                <?php if ($saved): ?>
                <div class="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
                    <i class="fa-solid fa-check-circle mr-2"></i>Settings saved successfully.
                </div>
                <?php endif; ?>

                <!-- ================================================= -->
                <!-- SECTION 1: DETECTION THRESHOLDS                    -->
                <!-- ================================================= -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800 flex items-center gap-3">
                        <i class="fa-solid fa-sliders text-indigo-400"></i>
                        <div>
                            <h3 class="text-base font-bold text-slate-100 font-sans">Detection Thresholds</h3>
                            <p class="text-xs text-slate-400">Tune AI sensitivity and risk-level boundaries</p>
                        </div>
                    </div>
                    <div class="p-6 space-y-5">
                        <div>
                            <div class="flex justify-between mb-2">
                                <label class="text-sm text-slate-300 font-medium">Synthetic Probability Threshold</label>
                                <span class="text-sm font-mono font-bold text-indigo-400" id="threshVal">75%</span>
                            </div>
                            <input type="range" min="0" max="100" value="75"
                                   oninput="document.getElementById('threshVal').textContent = this.value + '%'"
                                   class="w-full accent-indigo-500">
                            <p class="text-xs text-slate-500 mt-1">Calls scoring above this trigger an alert</p>
                        </div>

                        <div class="grid grid-cols-3 gap-3">
                            <div class="bg-[#0d111c] p-4 rounded-xl border border-emerald-500/30">
                                <p class="text-[10px] text-emerald-400 font-mono uppercase">Low Risk</p>
                                <p class="font-mono text-emerald-400 font-bold text-lg mt-1">0 - 35%</p>
                            </div>
                            <div class="bg-[#0d111c] p-4 rounded-xl border border-amber-500/30">
                                <p class="text-[10px] text-amber-400 font-mono uppercase">Medium Risk</p>
                                <p class="font-mono text-amber-400 font-bold text-lg mt-1">36 - 70%</p>
                            </div>
                            <div class="bg-[#0d111c] p-4 rounded-xl border border-red-500/30">
                                <p class="text-[10px] text-red-400 font-mono uppercase">High Risk</p>
                                <p class="font-mono text-red-400 font-bold text-lg mt-1">71 - 100%</p>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- ================================================= -->
                <!-- SECTION 2: API & INTEGRATION                       -->
                <!-- ================================================= -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800 flex items-center gap-3">
                        <i class="fa-solid fa-plug text-cyan-400"></i>
                        <div>
                            <h3 class="text-base font-bold text-slate-100 font-sans">API & Integration</h3>
                            <p class="text-xs text-slate-400">Backend, WebSocket, and Firebase connections</p>
                        </div>
                    </div>
                    <div class="p-6 space-y-3">
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-sm text-slate-400">Backend API URL</span>
                            <span class="font-mono text-sm text-slate-200"><?= BACKEND_API_URL ?></span>
                        </div>
                        <div class="flex justify-between py-3 border-b border-slate-800/40">
                            <span class="text-sm text-slate-400">WebSocket Endpoint</span>
                            <span class="font-mono text-sm text-slate-200"><?= BACKEND_WS_URL ?></span>
                        </div>
                        <div class="flex justify-between py-3">
                            <span class="text-sm text-slate-400">Firebase Project</span>
                            <span class="font-mono text-sm text-slate-200">vishing-project-fyp</span>
                        </div>
                    </div>
                </div>

                <!-- ================================================= -->
                <!-- SECTION 3: FORENSIC & COMPLIANCE                  -->
                <!-- ================================================= -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800 flex items-center gap-3">
                        <i class="fa-solid fa-fingerprint text-purple-400"></i>
                        <div>
                            <h3 class="text-base font-bold text-slate-100 font-sans">Forensic & Compliance</h3>
                            <p class="text-xs text-slate-400">Legal evidence handling and standards</p>
                        </div>
                    </div>
                    <div class="p-6 space-y-3">
                        <div class="flex justify-between items-center py-3 border-b border-slate-800/40">
                            <div>
                                <p class="text-sm text-slate-300">SHA-256 Verification</p>
                                <p class="text-xs text-slate-500">Cryptographic integrity check</p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                <i class="fa-solid fa-check mr-1"></i>Enabled
                            </span>
                        </div>
                        <div class="flex justify-between items-center py-3 border-b border-slate-800/40">
                            <div>
                                <p class="text-sm text-slate-300">Chain of Custody</p>
                                <p class="text-xs text-slate-500">Immutable access log</p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                <i class="fa-solid fa-check mr-1"></i>Active
                            </span>
                        </div>
                        <div class="flex justify-between items-center py-3">
                            <div>
                                <p class="text-sm text-slate-300">ACPO Compliance</p>
                                <p class="text-xs text-slate-500">ISO/IEC 27037 standard</p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                <i class="fa-solid fa-check mr-1"></i>Compliant
                            </span>
                        </div>
                    </div>
                </div>

                <!-- ================================================= -->
                <!-- SECTION 4: NOTIFICATIONS                          -->
                <!-- ================================================= -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800 flex items-center gap-3">
                        <i class="fa-solid fa-bell text-amber-400"></i>
                        <div>
                            <h3 class="text-base font-bold text-slate-100 font-sans">Notifications</h3>
                            <p class="text-xs text-slate-400">Alert preferences and delivery</p>
                        </div>
                    </div>
                    <div class="p-6 space-y-4">
                        <label class="flex items-center justify-between cursor-pointer">
                            <div>
                                <p class="text-sm text-slate-300">Email Alerts for Critical Threats</p>
                                <p class="text-xs text-slate-500">Send email when a spoofed call is detected</p>
                            </div>
                            <input type="checkbox" checked class="w-5 h-5 accent-indigo-500">
                        </label>
                        <label class="flex items-center justify-between cursor-pointer">
                            <div>
                                <p class="text-sm text-slate-300">Push Notifications</p>
                                <p class="text-xs text-slate-500">Browser-based real-time alerts</p>
                            </div>
                            <input type="checkbox" checked class="w-5 h-5 accent-indigo-500">
                        </label>
                        <label class="flex items-center justify-between cursor-pointer">
                            <div>
                                <p class="text-sm text-slate-300">Weekly Summary Report</p>
                                <p class="text-xs text-slate-500">Digest every Monday 9 AM</p>
                            </div>
                            <input type="checkbox" class="w-5 h-5 accent-indigo-500">
                        </label>
                    </div>
                </div>

                <!-- ================================================= -->
                <!-- SECTION 5: ACCOUNT & SECURITY                     -->
                <!-- ================================================= -->
                <div class="bg-[#111625] rounded-2xl border border-slate-800/80 overflow-hidden">
                    <div class="px-6 py-4 border-b border-slate-800 flex items-center gap-3">
                        <i class="fa-solid fa-user-shield text-emerald-400"></i>
                        <div>
                            <h3 class="text-base font-bold text-slate-100 font-sans">Account & Security</h3>
                            <p class="text-xs text-slate-400">Your credentials and session management</p>
                        </div>
                    </div>
                    <div class="p-6 space-y-3">
                        <div class="flex justify-between items-center py-3 border-b border-slate-800/40">
                            <div>
                                <p class="text-sm text-slate-300">Investigator Email</p>
                                <p class="text-xs text-slate-500">Used for login and alerts</p>
                            </div>
                            <span class="font-mono text-sm text-slate-200">investigator@vishingforensics.org</span>
                        </div>
                        <div class="flex justify-between items-center py-3 border-b border-slate-800/40">
                            <div>
                                <p class="text-sm text-slate-300">Two-Factor Authentication</p>
                                <p class="text-xs text-slate-500">TOTP-based login protection</p>
                            </div>
                            <span class="px-3 py-1 text-xs font-mono font-semibold rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/30">
                                <i class="fa-solid fa-check mr-1"></i>Enabled
                            </span>
                        </div>
                        <div class="flex justify-between items-center py-3">
                            <div>
                                <p class="text-sm text-slate-300">Last Login</p>
                                <p class="text-xs text-slate-500">Session active</p>
                            </div>
                            <span class="font-mono text-xs text-slate-400"><?= date('Y-m-d H:i') ?></span>
                        </div>
                        <div class="pt-3 border-t border-slate-800/40 flex gap-3">
                            <a href="profile.php" class="px-4 py-2 bg-indigo-600/20 text-indigo-400 border border-indigo-500/30 rounded-lg text-sm font-semibold hover:bg-indigo-600/30 transition">
                                <i class="fa-solid fa-user mr-1"></i>Edit Profile
                            </a>
                            <a href="logout.php" class="px-4 py-2 bg-red-600/20 text-red-400 border border-red-500/30 rounded-lg text-sm font-semibold hover:bg-red-600/30 transition">
                                <i class="fa-solid fa-right-from-bracket mr-1"></i>Logout
                            </a>
                        </div>
                    </div>
                </div>

            </div>
        </main>
    </div>
    <script src="alert_toast.js"></script>
    </body>
</html>

<?php include 'templates/footer.php'; ?>