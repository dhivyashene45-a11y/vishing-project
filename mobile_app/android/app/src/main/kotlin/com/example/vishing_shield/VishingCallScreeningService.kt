package com.example.vishing_shield

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.ContactsContract
import android.telecom.Call
import android.telecom.CallScreeningService
import android.telecom.TelecomManager
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.google.firebase.Firebase
import com.google.firebase.FirebaseApp
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.firestore.FieldValue
import com.google.firebase.firestore.FirebaseFirestore
import com.google.firebase.firestore.firestore

class VishingCallScreeningService : CallScreeningService() {
    companion object {
        const val TAG = "VS"
        const val BLOCKED_KEY = "blocked_numbers"
        const val REPORTED_KEY = "reported_numbers"
        const val RISK_KEY = "last_precall_risk"
        const val RISK_CHANNEL = "precall_risk_channel"
        const val RISK_NOTIFICATION_ID = 997    // 998: voice-check alert, 999: blocked call
    }

    override fun onScreenCall(callDetails: Call.Details) {
        try {
            FirebaseApp.initializeApp(this)
        } catch (_: Exception) {}

        val handleNumber = callDetails.handle?.schemeSpecificPart
        val hidden = handleNumber.isNullOrBlank() ||
            callDetails.handlePresentation != TelecomManager.PRESENTATION_ALLOWED
        val rawIncomingNumber = if (handleNumber.isNullOrBlank()) "Unknown" else handleNumber
        val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
        val responseBuilder = CallResponse.Builder()

        val contactsReadable = ContextCompat.checkSelfPermission(this, Manifest.permission.READ_CONTACTS) ==
            PackageManager.PERMISSION_GRANTED
        val resolvedContactName = if (hidden) null else lookupContactNameNative(rawIncomingNumber)
        val isSavedContact = !resolvedContactName.isNullOrBlank()
        val isOutgoing = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q &&
            callDetails.callDirection == Call.Details.DIRECTION_OUTGOING

        val verificationStatus = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            callDetails.callerNumberVerificationStatus
        } else {
            0
        }

        // Save caller/receiver metadata so Module 2 has exact caller ID & verification context
        prefs.edit()
            .putString("last_incoming_number", rawIncomingNumber)
            .putString("last_contact_name", resolvedContactName ?: "")
            .putBoolean("is_saved_contact", isSavedContact)
            .putInt("caller_verification_status", verificationStatus)
            .putLong("last_call_timestamp", System.currentTimeMillis())
            .apply()

        try {
            // Stored under the user's own account, so other users cannot read it.
            val uid = FirebaseAuth.getInstance().currentUser?.uid
            if (uid != null) FirebaseFirestore.getInstance()
                .collection("users").document(uid)
                .collection("state").document("latest_call")
                .set(
                    hashMapOf(
                        "phone_number" to rawIncomingNumber,
                        "contact_name" to (resolvedContactName ?: "Unknown Caller"),
                        "is_saved_contact" to isSavedContact,
                        "caller_verification_status" to verificationStatus,
                        "direction" to if (isOutgoing) "OUTGOING" else "INCOMING",
                        "timestamp" to FieldValue.serverTimestamp()
                    )
                )
        } catch (_: Exception) {}

        // Outgoing call metadata bypass (allowed without blocking)
        if (isOutgoing) {
            logCallToFirestoreDirect(
                phoneNumber = rawIncomingNumber,
                contactName = resolvedContactName ?: "Unknown Caller",
                status = "Not analysed",
                confidence = 0.0,
                reason = "Outgoing call: not analysed."
            )
            responseBuilder.setDisallowCall(false)
            respondToCall(callDetails, responseBuilder.build())
            return
        }

        // Module 1: pre-call risk, worked out on the phone with no network (Android waits only a few seconds).
        val listed = if (hidden) PreCallRisk.Listed.NONE else PreCallRisk.listed(
            rawIncomingNumber,
            prefs.getStringSet(BLOCKED_KEY, emptySet()) ?: emptySet(),
            prefs.getStringSet(REPORTED_KEY, emptySet()) ?: emptySet()
        )
        // Investigator blocklist, synced by the app (ScamList) into Flutter's shared_preferences.
        val flaggedCase = if (hidden) null else flaggedEntry(rawIncomingNumber)
        val flag = when {
            flaggedCase == null -> PreCallRisk.Flag.NONE
            userAllowed(rawIncomingNumber) -> PreCallRisk.Flag.ALLOWED
            else -> PreCallRisk.Flag.FLAGGED
        }
        val risk = PreCallRisk.score(
            if (hidden) null else rawIncomingNumber, hidden,
            if (hidden) false else if (contactsReadable) isSavedContact else null, listed, flag
        )
        saveRiskForThisCall(prefs, rawIncomingNumber, risk)
        Log.i(TAG, "pre-call risk ${risk.level} (${risk.score}) hidden=$hidden listed=$listed flag=$flag reasons=${risk.reasons}")

        // Only numbers the user blocked are rejected. Never reject on the score alone.
        if (listed == PreCallRisk.Listed.BLOCKED) {
            responseBuilder.setDisallowCall(true)
                .setRejectCall(true)
                .setSkipCallLog(false)
                .setSkipNotification(true)
            respondToCall(callDetails, responseBuilder.build())
            showBlockedNotification(rawIncomingNumber, "Caller ($rawIncomingNumber) blocked: you blocked this number.", false)
            logCallToFirestoreDirect(
                phoneNumber = rawIncomingNumber,
                contactName = resolvedContactName ?: "Unknown Caller",
                status = "High",
                confidence = 0.0,
                reason = "Blocked by user blacklist rule",
                preCallRisk = risk.toMap()
            )
            return
        }

        // On the investigator blocklist: rejected before it rings, unless this user allowed the number.
        if (flag == PreCallRisk.Flag.FLAGGED) {
            val reason = "Blocked: flagged by investigator" + (flaggedCase?.let { if (it.isNotEmpty()) " ($it)" else "" } ?: "")
            responseBuilder.setDisallowCall(true)
                .setRejectCall(true)
                .setSkipCallLog(false)
                .setSkipNotification(true)
            respondToCall(callDetails, responseBuilder.build())
            Log.i(TAG, "pre-call: call rejected, $reason")
            showBlockedNotification(rawIncomingNumber, "$rawIncomingNumber - $reason.", true)
            logCallToFirestoreDirect(
                phoneNumber = rawIncomingNumber,
                contactName = resolvedContactName ?: "Unknown Caller",
                status = "High",
                confidence = 0.0,
                reason = reason,
                preCallRisk = risk.toMap()
            )
            return
        }

        // "Silence high-risk calls" (Settings, default off): the phone does not ring, the call is
        // not rejected and still shows as a missed call. Never for a number the user allowed.
        val silence = risk.level == "high" && flag != PreCallRisk.Flag.ALLOWED &&
            silenceHighRisk() && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
        responseBuilder.setDisallowCall(false)
            .setRejectCall(false)
            .setSkipCallLog(false)
            .setSkipNotification(false)
        if (silence) responseBuilder.setSilenceCall(true)
        respondToCall(callDetails, responseBuilder.build())

        showRiskNotification(if (hidden) null else rawIncomingNumber, risk, silence)
        if (silence) {
            logCallToFirestoreDirect(
                phoneNumber = rawIncomingNumber,
                contactName = resolvedContactName ?: "Unknown Caller",
                status = "Not analysed",
                confidence = 0.0,
                reason = "Silenced: high pre-call risk.",
                preCallRisk = risk.toMap()
            )
        }
    }

    /** Case ID ("" if none) when the number is on the investigator blocklist, else null. */
    private fun flaggedEntry(number: String): String? {
        val prefs = flutterPrefs()
        val json = prefs.getString("flutter.scam_numbers", null)
        val syncedAt = try { prefs.getLong("flutter.scam_numbers_synced_at", 0L) } catch (_: Exception) { 0L }
        val synced = if (syncedAt > 0) java.text.DateFormat.getDateTimeInstance().format(java.util.Date(syncedAt)) else "never"
        if (json == null) {
            Log.i(TAG, "blocklist: no list on this phone (synced: $synced)")
            return null
        }
        return try {
            val list = JSONArray(json)
            val hit = (0 until list.length()).map { list.getJSONObject(it) }
                .firstOrNull { PreCallRisk.sameNumber(it.optString("number"), number) }
            Log.i(TAG, "blocklist: ${list.length()} numbers (synced: $synced); caller $number = " +
                "${PreCallRisk.toE164(number)}; on the list: ${hit != null}")
            hit?.let { if (it.isNull("caseId")) "" else it.optString("caseId") }
        } catch (e: Exception) {
            Log.w(TAG, "blocklist could not be read: $e")
            null
        }
    }

    /** "Allow this number" (call history or notification): overrides the blocklist on this phone. */
    private fun userAllowed(number: String): Boolean {
        val json = flutterPrefs().getString("flutter.scam_allowed", null) ?: return false
        return try {
            val list = JSONArray(json)
            (0 until list.length()).any { PreCallRisk.sameNumber(list.getString(it), number) }
        } catch (_: Exception) {
            false
        }
    }

    private fun flutterPrefs() = getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)

    /** Flutter's shared_preferences file: the Settings switch "Silence high-risk calls". */
    private fun silenceHighRisk(): Boolean =
        getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
            .getBoolean("flutter.silence_high_risk", false)

    /** For the call log written after the call (MainActivity.getLatestCallMetadata). */
    private fun saveRiskForThisCall(prefs: android.content.SharedPreferences, number: String, risk: PreCallRisk.Result) {
        val json = JSONObject()
            .put("number", number)
            .put("level", risk.level)
            .put("score", risk.score)
            .put("reasons", JSONArray(risk.reasons))
            .put("at", System.currentTimeMillis())
        prefs.edit().putString(RISK_KEY, json.toString()).apply()
    }

    private fun showRiskNotification(number: String?, risk: PreCallRisk.Result, silenced: Boolean) {
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(RISK_CHANNEL, "Caller risk while ringing", NotificationManager.IMPORTANCE_HIGH)
            )
        }
        val title = "Caller risk: ${risk.level.uppercase()} (${risk.score}/100)" + if (silenced) " - silenced" else ""
        val text = (number ?: "Hidden number") + ": " +
            (risk.reasons.joinToString(" ").ifEmpty { "No warning signs." }) +
            "\nVoice check runs on Vishing Shield calls."
        val builder = NotificationCompat.Builder(this, RISK_CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_shield)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_STATUS)
            .setColor(ContextCompat.getColor(this, R.color.vs_purple))
            .setTimeoutAfter(90_000)
            .setAutoCancel(true)
        if (number != null) {
            builder.addAction(0, "Block number", actionIntent(PreCallActionReceiver.BLOCK, number))
            builder.addAction(0, "Report as scam", actionIntent(PreCallActionReceiver.REPORT, number))
        }
        try {
            manager.notify(RISK_NOTIFICATION_ID, builder.build())
        } catch (e: SecurityException) {
            Log.w(TAG, "risk notification not shown: $e")       // notification permission off
        }
    }

    private fun actionIntent(action: String, number: String): PendingIntent {
        val intent = Intent(this, PreCallActionReceiver::class.java)
            .setAction(action)
            .putExtra(PreCallActionReceiver.EXTRA_NUMBER, number)
        return PendingIntent.getBroadcast(
            this, (action + number).hashCode(), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    private fun lookupContactNameNative(phoneNumber: String): String? {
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
            val projection = arrayOf(ContactsContract.PhoneLookup.DISPLAY_NAME)
            contentResolver.query(uri, projection, null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIndex = cursor.getColumnIndex(ContactsContract.PhoneLookup.DISPLAY_NAME)
                    if (nameIndex != -1) {
                        val name = cursor.getString(nameIndex)
                        if (!name.isNullOrBlank()) return name
                    }
                }
            }
            null
        } catch (_: Exception) {
            null
        }
    }

    private fun showBlockedNotification(phoneNumber: String, text: String, investigatorFlag: Boolean) {
        val channelId = "spam_calls_channel"
        val notificationManager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                channelId,
                "Suspicious Call Alerts",
                NotificationManager.IMPORTANCE_MAX
            )
            notificationManager.createNotificationChannel(channel)
        }

        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra("route", "/forensic_report")
            putExtra("blocked_number", phoneNumber)
        }

        val pendingIntent = PendingIntent.getActivity(
            this,
            999,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val builder = NotificationCompat.Builder(this, channelId)
            .setSmallIcon(R.drawable.ic_stat_shield)
            .setContentTitle("Call blocked")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setColor(ContextCompat.getColor(this, R.color.vs_purple))
            .setContentIntent(pendingIntent)
            .setAutoCancel(true)
        if (investigatorFlag) {
            builder.addAction(0, "Allow this number", actionIntent(PreCallActionReceiver.ALLOW, phoneNumber))
        }
        notificationManager.notify(999, builder.build())
    }

    private fun logCallToFirestoreDirect(
        phoneNumber: String,
        contactName: String,
        status: String,
        confidence: Double,
        reason: String,
        preCallRisk: Map<String, Any>? = null
    ) {
        try {
            val db = FirebaseFirestore.getInstance()
            val user = FirebaseAuth.getInstance().currentUser ?: return

            val logData = hashMapOf(
                "ownerUid" to user.uid,
                "userEmail" to (user.email ?: ""),
                "phone_number" to phoneNumber,
                "contact_name" to contactName,
                "status" to status,
                "isSpoofed" to false, // blocked by number only; the voice was not analysed
                "contact_type" to if (contactName == "Unknown Caller") "Unknown" else "Saved Contact",
                "confidenceScore" to confidence,
                "terminationReason" to reason,
                "timestamp" to FieldValue.serverTimestamp()
            )
            if (preCallRisk != null) {
                logData["preCallRisk"] = preCallRisk
                logData["direction"] = "incoming"
            }
            db.collection("call_logs").add(logData)
        } catch (_: Exception) {}
    }
}