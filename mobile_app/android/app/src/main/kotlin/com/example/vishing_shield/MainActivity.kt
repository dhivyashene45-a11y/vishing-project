package com.example.vishing_shield

import android.Manifest
import android.app.role.RoleManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioManager
import android.media.Ringtone
import android.media.RingtoneManager
import android.net.Uri
import android.util.Log
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.CallLog
import android.provider.ContactsContract
import android.telecom.TelecomManager
import android.view.WindowManager
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val CHANNEL_BLOCKED = "com.example.vishing_shield/blocked_call"
    private val CHANNEL_ROLE = "com.example.vishing_shield/role"

    private var blockedChannel: MethodChannel? = null
    private var notificationPayload: String? = null
    private var pendingBlockedNumber: String? = null
    private var ringtone: Ringtone? = null
    private var proximityLock: PowerManager.WakeLock? = null
    /** Batch screens (simulated caller) keep the screen on between calls too. */
    private var keepScreenOn = false

    /** In-app calls: keep the app awake, and turn the screen off near the ear. */
    private fun setCallMode(on: Boolean, proximity: Boolean = true) {
        if (on) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            val power = getSystemService(Context.POWER_SERVICE) as PowerManager
            if (proximity && proximityLock == null &&
                power.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK)
            ) {
                proximityLock = power.newWakeLock(
                    PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK, "vishing_shield:call"
                ).apply { acquire(2 * 60 * 60 * 1000L) }
            }
        } else {
            if (!keepScreenOn) window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            proximityLock?.let { if (it.isHeld) it.release() }
            proximityLock = null
        }
    }

    private fun setRinging(on: Boolean) {
        ringtone?.stop()
        ringtone = null
        if (on) {
            ringtone = RingtoneManager.getRingtone(
                this, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
            )?.apply {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) isLooping = true
                play()
            }
        }
    }

    override fun onDestroy() {
        setRinging(false)
        setCallMode(false)
        super.onDestroy()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handleIntent(intent)
        ensureCallPermissions()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun ensureCallPermissions() {
        val perms = mutableListOf(
            Manifest.permission.READ_PHONE_STATE,
            Manifest.permission.READ_CALL_LOG,
            Manifest.permission.READ_CONTACTS,
            Manifest.permission.RECORD_AUDIO
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            perms.add(Manifest.permission.ANSWER_PHONE_CALLS)
        }
        val missing = perms.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 2001)
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)

        blockedChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL_BLOCKED)
        blockedChannel?.setMethodCallHandler { call, result ->
            handleMethodCall(call.method, call.arguments, result)
        }

        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL_ROLE).setMethodCallHandler { call, result ->
            handleMethodCall(call.method, call.arguments, result)
        }

        if (pendingBlockedNumber != null) {
            blockedChannel?.invokeMethod("onCallBlocked", mapOf("number" to pendingBlockedNumber))
        }
    }

    private fun handleMethodCall(method: String, arguments: Any?, result: MethodChannel.Result) {
        when (method) {
            "requestRole" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    val roleManager = getSystemService(Context.ROLE_SERVICE) as RoleManager
                    val isHeld = roleManager.isRoleHeld(RoleManager.ROLE_CALL_SCREENING)
                    if (!isHeld) {
                        val intent = roleManager.createRequestRoleIntent(RoleManager.ROLE_CALL_SCREENING)
                        startActivityForResult(intent, 1001)
                    }
                }
                result.success(true)
            }
            "isScreeningRoleHeld" -> {
                result.success(
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q &&
                        (getSystemService(Context.ROLE_SERVICE) as RoleManager)
                            .isRoleHeld(RoleManager.ROLE_CALL_SCREENING)
                )
            }
            "listedNumbers" -> {
                val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
                result.success(mapOf(
                    "blocked" to (prefs.getStringSet(VishingCallScreeningService.BLOCKED_KEY, emptySet()) ?: emptySet()).toList(),
                    "reported" to (prefs.getStringSet(VishingCallScreeningService.REPORTED_KEY, emptySet()) ?: emptySet()).toList()
                ))
            }
            "openDialer" -> {
                // ACTION_DIAL opens the phone app with the number filled in; the user presses Call.
                // Never ACTION_CALL: nothing is dialled automatically (and no CALL_PHONE permission).
                val number = (arguments as? Map<*, *>)?.get("number") as? String ?: "997"
                try {
                    startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(number)))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    result.success(true)
                } catch (e: Exception) {
                    result.error("no_dialer", e.toString(), null)
                }
            }
            "blockNumber" -> {
                // "Block number" in the app: the same list as the notification's button (SIM calls
                // from it are rejected before they ring; the app refuses in-app calls from it).
                val number = (arguments as? Map<*, *>)?.get("number") as? String
                if (number.isNullOrBlank()) {
                    result.error("no_number", "No number", null)
                } else {
                    PreCallActionReceiver.add(this, VishingCallScreeningService.BLOCKED_KEY,
                        PreCallRisk.toE164(number) ?: number)
                    Log.i(VishingCallScreeningService.TAG, "blocked by the user in the app")
                    result.success(true)
                }
            }
            "isBlocked" -> {
                val number = (arguments as? Map<*, *>)?.get("number") as? String
                val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
                val blocked = prefs.getStringSet(VishingCallScreeningService.BLOCKED_KEY, emptySet()) ?: emptySet()
                result.success(PreCallRisk.listed(number, blocked, emptySet()) == PreCallRisk.Listed.BLOCKED)
            }
            "clearListedNumbers" -> {
                getSharedPreferences("VishingCache", Context.MODE_PRIVATE).edit()
                    .remove(VishingCallScreeningService.BLOCKED_KEY)
                    .remove(VishingCallScreeningService.REPORTED_KEY)
                    .apply()
                result.success(true)
            }
            "syncBlockedNumbers" -> {
                @Suppress("UNCHECKED_CAST")
                val numbersList = arguments as? List<String> ?: emptyList()
                val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
                prefs.edit().putStringSet("blocked_numbers", numbersList.toSet()).apply()
                result.success(true)
            }
            "getLastIncomingNumber" -> {
                val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
                val lastNum = prefs.getString("last_incoming_number", null)
                result.success(lastNum)
            }
            "getLatestCallMetadata" -> {
                val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
                var number = prefs.getString("last_incoming_number", null)
                var contactName = prefs.getString("last_contact_name", null)
                var isSaved = prefs.getBoolean("is_saved_contact", false)
                val cachedTime = prefs.getLong("last_call_timestamp", 0L)
                val cacheIsFresh = System.currentTimeMillis() - cachedTime <= 60_000L

                // Android caller-number verification (STIR/SHAKEN), written by VishingCallScreeningService:
                // 0 = NOT_VERIFIED, 1 = PASSED, 2 = FAILED. Only trust it if it belongs to the current call.
                val verificationStatus =
                    if (cacheIsFresh) prefs.getInt("caller_verification_status", 0) else 0

                // Fallback: if VishingCache is empty or older than 60 s, query Android's CallLog directly
                if (number.isNullOrBlank() || number == "Unknown" || !cacheIsFresh) {
                    if (ContextCompat.checkSelfPermission(this, Manifest.permission.READ_CALL_LOG)
                        == PackageManager.PERMISSION_GRANTED
                    ) {
                        try {
                            contentResolver.query(
                                CallLog.Calls.CONTENT_URI,
                                arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.CACHED_NAME),
                                null,
                                null,
                                "${CallLog.Calls.DATE} DESC LIMIT 1"
                            )?.use { cursor ->
                                if (cursor.moveToFirst()) {
                                    val logNum = cursor.getString(0)
                                    val logName = cursor.getString(1)
                                    if (!logNum.isNullOrBlank()) {
                                        number = logNum
                                        contactName = logName ?: ""
                                        isSaved = !logName.isNullOrBlank()
                                    }
                                }
                            }
                        } catch (_: Exception) {}
                    }
                }

                // Final contact lookup if we have a number but no contactName yet
                if (!number.isNullOrBlank() && number != "Unknown" && contactName.isNullOrBlank()) {
                    val resolved = queryContactName(number!!)
                    if (!resolved.isNullOrBlank()) {
                        contactName = resolved
                        isSaved = true
                    }
                }

                result.success(
                    mapOf(
                        "phone_number" to (number ?: "Unknown Number"),
                        "contact_name" to (if (!contactName.isNullOrBlank()) contactName else "Unknown Caller"),
                        "is_saved_contact" to isSaved,
                        "caller_verification_status" to verificationStatus,
                        "pre_call_risk" to preCallRiskFor(prefs, number)
                    )
                )
            }
            "setCallMode" -> {
                val args = arguments as? Map<*, *>
                setCallMode(args?.get("on") == true, args?.get("proximity") != false)
                result.success(null)
            }
            "keepScreenOn" -> {
                keepScreenOn = (arguments as? Map<*, *>)?.get("on") == true
                if (keepScreenOn) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                result.success(null)
            }
            "setRinging" -> {
                setRinging((arguments as? Map<*, *>)?.get("on") == true)
                result.success(null)
            }
            "setSpeakerphoneOn" -> {
                val enable = (arguments as? Map<*, *>)?.get("enable") as? Boolean ?: false
                try {
                    val audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
                    audioManager.mode = AudioManager.MODE_IN_CALL
                    audioManager.isSpeakerphoneOn = enable
                    result.success(true)
                } catch (_: Exception) {
                    result.success(false)
                }
            }
            "lookupContactName" -> {
                val args = arguments as? Map<*, *>
                val phoneNumber = args?.get("phoneNumber") as? String ?: ""
                result.success(queryContactName(phoneNumber))
            }
            "getNotificationPayload" -> {
                val payload = notificationPayload
                notificationPayload = null
                result.success(payload)
            }
            "getInitialBlockedNumber" -> {
                val number = pendingBlockedNumber
                pendingBlockedNumber = null
                result.success(number)
            }
            "endCall" -> {
                val success = terminateActiveCall()
                if (success) {
                    result.success(true)
                } else {
                    result.error("UNAVAILABLE", "Cannot terminate active call via TelecomManager.", null)
                }
            }
            else -> result.notImplemented()
        }
    }

    /** The screening service's pre-call risk, only if it belongs to this call (same number, recent). */
    private fun preCallRiskFor(prefs: android.content.SharedPreferences, number: String?): Map<String, Any>? {
        return try {
            val json = org.json.JSONObject(prefs.getString(VishingCallScreeningService.RISK_KEY, null) ?: return null)
            if (System.currentTimeMillis() - json.getLong("at") > 180_000L) return null
            val saved = json.getString("number")
            val hiddenBoth = saved == "Unknown" && (number.isNullOrBlank() || number == "Unknown")
            if (!hiddenBoth && (number == null || !PreCallRisk.sameNumber(saved, number))) return null
            val reasons = json.getJSONArray("reasons")
            mapOf(
                "level" to json.getString("level"),
                "score" to json.getInt("score"),
                "reasons" to List(reasons.length()) { reasons.getString(it) },
                "source" to "phone"
            )
        } catch (_: Exception) {
            null
        }
    }

    private fun queryContactName(phoneNumber: String): String? {
        if (phoneNumber.isBlank() || phoneNumber == "Unknown") return null
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.READ_CONTACTS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            return null
        }

        return try {
            val uri = Uri.withAppendedPath(
                ContactsContract.PhoneLookup.CONTENT_FILTER_URI,
                Uri.encode(phoneNumber)
            )
            contentResolver.query(
                uri,
                arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME),
                null,
                null,
                null
            )?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(ContactsContract.PhoneLookup.DISPLAY_NAME)
                    if (idx != -1) {
                        val name = cursor.getString(idx)
                        if (!name.isNullOrBlank()) return name
                    }
                }
            }
            null
        } catch (_: Exception) {
            null
        }
    }

    private fun terminateActiveCall(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            val telecomManager = getSystemService(Context.TELECOM_SERVICE) as TelecomManager
            try {
                @Suppress("DEPRECATION")
                telecomManager.endCall()
            } catch (e: SecurityException) {
                false
            }
        } else {
            false
        }
    }

    private fun handleIntent(intent: Intent?) {
        val blockedNumber = intent?.getStringExtra("blocked_number")
        if (!blockedNumber.isNullOrEmpty()) {
            pendingBlockedNumber = blockedNumber
            blockedChannel?.invokeMethod("onCallBlocked", mapOf("number" to blockedNumber))
        }

        val phoneNumber = intent?.getStringExtra("phoneNumber")
        if (!phoneNumber.isNullOrEmpty()) {
            notificationPayload = phoneNumber
        }
    }
}