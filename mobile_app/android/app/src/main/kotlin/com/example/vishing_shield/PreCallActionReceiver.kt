package com.example.vishing_shield

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import org.json.JSONArray

/**
 * Buttons on the caller-risk notification. Both lists stay on this phone (VishingCache):
 * a blocked number is rejected next time, a reported number adds +45 to its pre-call risk.
 */
class PreCallActionReceiver : BroadcastReceiver() {
    companion object {
        const val BLOCK = "com.example.vishing_shield.BLOCK_NUMBER"
        const val REPORT = "com.example.vishing_shield.REPORT_NUMBER"
        const val ALLOW = "com.example.vishing_shield.ALLOW_NUMBER"
        const val EXTRA_NUMBER = "number"

        fun add(context: Context, key: String, number: String) {
            val prefs = context.getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
            val set = (prefs.getStringSet(key, emptySet()) ?: emptySet()).toMutableSet()
            set.add(number)
            prefs.edit().putStringSet(key, set).apply()
        }

        /** Same store as the app's ScamList.allow: a JSON list in Flutter's shared_preferences. */
        fun allow(context: Context, number: String) {
            val prefs = context.getSharedPreferences("FlutterSharedPreferences", Context.MODE_PRIVATE)
            val list = try {
                JSONArray(prefs.getString("flutter.scam_allowed", null) ?: "[]")
            } catch (_: Exception) {
                JSONArray()
            }
            if ((0 until list.length()).none { PreCallRisk.sameNumber(list.getString(it), number) }) {
                list.put(number)
            }
            prefs.edit().putString("flutter.scam_allowed", list.toString()).apply()
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        val number = intent.getStringExtra(EXTRA_NUMBER) ?: return
        if (intent.action == ALLOW) {
            allow(context, number)
            Log.i(VishingCallScreeningService.TAG, "pre-call: $number allowed by the user (investigator blocklist)")
            (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).cancel(999)
            return
        }
        val key = when (intent.action) {
            BLOCK -> VishingCallScreeningService.BLOCKED_KEY
            REPORT -> VishingCallScreeningService.REPORTED_KEY
            else -> return
        }
        add(context, key, number)
        Log.i(VishingCallScreeningService.TAG, "pre-call: $number added to $key")
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
            .cancel(VishingCallScreeningService.RISK_NOTIFICATION_ID)
    }
}
