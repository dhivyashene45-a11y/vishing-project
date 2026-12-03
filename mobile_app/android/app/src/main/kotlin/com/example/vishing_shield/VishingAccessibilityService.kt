package com.example.vishing_shield

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.content.Intent
import android.util.Log
import android.view.accessibility.AccessibilityEvent

/**
 * Minimal accessibility service.
 *
 * It does NOT read the screen or the user's input. Its only purpose: on some Android
 * devices, an app with an enabled accessibility service is allowed to keep receiving
 * real microphone audio during a phone call (instead of silence), which makes live
 * in-call voice analysis possible. Device-dependent: verify with the [VS] rms logs.
 */
class VishingAccessibilityService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        setEnabledFlag(true)
        Log.i("VishingA11y", "Accessibility service connected")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // Intentionally empty: no screen content is read or stored.
    }

    override fun onInterrupt() {}

    override fun onUnbind(intent: Intent?): Boolean {
        setEnabledFlag(false)
        Log.i("VishingA11y", "Accessibility service disconnected")
        return super.onUnbind(intent)
    }

    private fun setEnabledFlag(enabled: Boolean) {
        getSharedPreferences("VishingCache", Context.MODE_PRIVATE)
            .edit().putBoolean("accessibility_enabled", enabled).apply()
    }
}