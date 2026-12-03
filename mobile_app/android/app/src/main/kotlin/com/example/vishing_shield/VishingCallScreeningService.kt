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
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.google.firebase.Firebase
import com.google.firebase.FirebaseApp
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.firestore.FieldValue
import com.google.firebase.firestore.FirebaseFirestore
import com.google.firebase.firestore.firestore

class VishingCallScreeningService : CallScreeningService() {

    override fun onScreenCall(callDetails: Call.Details) {
        try {
            FirebaseApp.initializeApp(this)
        } catch (_: Exception) {}

        val rawIncomingNumber = callDetails.handle?.schemeSpecificPart ?: "Unknown"
        val prefs = getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
        val responseBuilder = CallResponse.Builder()

        val resolvedContactName = lookupContactNameNative(rawIncomingNumber)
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
                status = "Normal",
                confidence = 0.0,
                reason = "Outgoing call (not an incoming spoof evaluation)"
            )
            responseBuilder.setDisallowCall(false)
            respondToCall(callDetails, responseBuilder.build())
            return
        }

        // Only block if explicitly added to user's manual blacklist; never assume saved contacts are safe
        // or international/unknown numbers are automatically spoofed.
        if (checkBlacklist(rawIncomingNumber, prefs)) {
            val blockReason = "Blocked by user blacklist rule"
            responseBuilder.setDisallowCall(true)
                .setRejectCall(true)
                .setSkipCallLog(false)
                .setSkipNotification(true)

            respondToCall(callDetails, responseBuilder.build())
            showBlockedNotification(rawIncomingNumber)
            logCallToFirestoreDirect(
                phoneNumber = rawIncomingNumber,
                contactName = resolvedContactName ?: "Unknown Caller",
                status = "High",
                confidence = 0.0,
                reason = blockReason
            )
            return
        }

        // Allow incoming call through so Module 2 ML voice + number/mask analysis evaluates it
        responseBuilder.setDisallowCall(false)
            .setRejectCall(false)
            .setSkipCallLog(false)
            .setSkipNotification(false)

        respondToCall(callDetails, responseBuilder.build())
    }

    private fun checkBlacklist(phoneNumber: String, prefs: android.content.SharedPreferences): Boolean {
        val blockedSet = prefs.getStringSet("blocked_numbers", emptySet()) ?: emptySet()
        if (blockedSet.isEmpty()) return false

        val normalizedIncoming = phoneNumber.replace(Regex("[^0-9]"), "")
        if (normalizedIncoming.length < 7) return false

        for (blocked in blockedSet) {
            val normalizedBlocked = blocked.replace(Regex("[^0-9]"), "")
            if (normalizedBlocked.length < 7) continue

            if (normalizedIncoming == normalizedBlocked ||
                normalizedIncoming.endsWith(normalizedBlocked) ||
                normalizedBlocked.endsWith(normalizedIncoming)
            ) {
                return true
            }
        }
        return false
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

    private fun showBlockedNotification(phoneNumber: String) {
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

        val notification = NotificationCompat.Builder(this, channelId)
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentTitle("🚨 BLOCKED CALL ALERT")
            .setContentText("Caller ($phoneNumber) blocked via user blacklist. Tap to view report.")
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setColor(android.graphics.Color.parseColor("#EF4444"))
            .setContentIntent(pendingIntent)
            .setAutoCancel(true)
            .build()

        notificationManager.notify(999, notification)
    }

    private fun logCallToFirestoreDirect(
        phoneNumber: String,
        contactName: String,
        status: String,
        confidence: Double,
        reason: String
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
            db.collection("call_logs").add(logData)
        } catch (_: Exception) {}
    }
}