package com.example.vishing_shield

/**
 * Module 1 for normal SIM calls: risk of the caller's number, worked out on the phone while it
 * rings (no network). Plain Kotlin, so it is unit-tested without a phone.
 *
 * Points (fixed weights, chosen by hand):
 *   hidden number                          +25
 *   foreign number (not +60)               +10
 *   unusual Malaysian length or format     +10
 *   not in your contacts                   +15  (a hidden number cannot be matched either)
 *   number you blocked or reported         +45
 *   number on the investigator blocklist   +60  (always High; the call is rejected unless you allowed it)
 * High >= 60, Medium 30-59, Low < 30.
 */
object PreCallRisk {
    const val HIDDEN = 25
    const val FOREIGN = 10
    const val UNUSUAL = 10
    const val NOT_IN_CONTACTS = 15
    const val LISTED = 45
    const val FLAGGED = 60
    const val HIGH = 60
    const val MEDIUM = 30

    enum class Listed { NONE, BLOCKED, REPORTED }

    /** Investigator blocklist: not on it, on it, or on it but allowed by this user on this phone. */
    enum class Flag { NONE, FLAGGED, ALLOWED }

    data class Result(val score: Int, val level: String, val reasons: List<String>) {
        fun toMap(): Map<String, Any> =
            mapOf("level" to level, "score" to score, "reasons" to reasons, "source" to "phone")
    }

    /**
     * number: the caller ID as Android gives it, or null/blank when hidden.
     * inContacts: true/false, or null when the contacts could not be checked (no permission).
     */
    fun score(number: String?, hidden: Boolean, inContacts: Boolean?, listed: Listed,
              flag: Flag = Flag.NONE): Result {
        var points = 0
        val reasons = mutableListOf<String>()
        fun add(p: Int, reason: String) {
            points += p
            reasons.add(reason)
        }

        val clean = clean(number)
        if (hidden || clean.isEmpty()) {
            add(HIDDEN, "Hidden or withheld number.")
            add(NOT_IN_CONTACTS, "A hidden number cannot be matched to your contacts.")
        } else {
            val national = malaysianNational(clean)
            if (national == null) {
                add(FOREIGN, "Foreign number (not a Malaysian +60 number).")
            } else if (!validMalaysian(clean, national)) {
                add(UNUSUAL, "Unusual length or format for a Malaysian number.")
            }
            when (inContacts) {
                false -> add(NOT_IN_CONTACTS, "Not in your contacts.")
                null -> reasons.add("Your contacts were not checked (no permission).")
                true -> {}
            }
            when (flag) {
                Flag.FLAGGED -> add(FLAGGED, "Flagged by investigator.")
                Flag.ALLOWED -> add(FLAGGED, "Flagged by investigator (you allowed this number).")
                Flag.NONE -> {}
            }
            when (listed) {
                Listed.BLOCKED -> add(LISTED, "You blocked this number.")
                Listed.REPORTED -> add(LISTED, "You reported this number as a scam.")
                Listed.NONE -> {}
            }
        }
        val score = points.coerceAtMost(100)
        val level = if (score >= HIGH) "high" else if (score >= MEDIUM) "medium" else "low"
        return Result(score, level, reasons)
    }

    /** Digits only, with a leading + kept. */
    fun clean(number: String?): String {
        val n = (number ?: "").trim()
        val digits = n.filter { it.isDigit() }
        return if (n.startsWith("+") && digits.isNotEmpty()) "+$digits" else digits
    }

    /** The Malaysian national number (without 0 or +60), or null for a foreign number. */
    fun malaysianNational(clean: String): String? = when {
        clean.startsWith("+60") -> clean.substring(3)
        clean.startsWith("+") -> null
        clean.startsWith("0060") -> clean.substring(4)
        clean.startsWith("00") -> null
        clean.startsWith("0") -> clean.substring(1)
        clean.startsWith("60") && clean.length in 11..12 -> clean.substring(2)
        else -> clean                       // no prefix: short codes, 1-300/1-800 numbers
    }

    // No Regex in this object. A Regex is compiled when the class loads, and Android's ICU
    // engine rejects some patterns the JVM accepts: "(?U)[\s\-().]" passed every unit test on the
    // laptop and crashed the screening service on a real call. Plain character checks behave the
    // same on both; androidTest/PreCallRiskDeviceTest runs the format table on the phone.

    /** ASCII digits only (Char.isDigit would also accept Arabic-Indic and other digits). */
    private fun asciiDigits(s: String) = s.isNotEmpty() && s.all { it in '0'..'9' }

    fun validMalaysian(clean: String, national: String): Boolean {
        val hasPrefix = clean.startsWith("+") || clean.startsWith("0") || clean.startsWith("60")
        if (!hasPrefix) {
            // 999, 997, operator and bank short codes; 1-300/1-700/1-800 written without a prefix
            val shortCode = clean.length in 3..6 && asciiDigits(clean)
            val tollFree = clean.length == 10 && asciiDigits(clean) &&
                clean[0] == '1' && clean[1] in "378" && clean.startsWith("00", 2)
            return shortCode || tollFree
        }
        if (!asciiDigits(national)) return false
        val mobileOrTollFree = national[0] == '1' && national.length in 9..10  // 01x-xxx xxxx(x)
        val fixedLine = national[0] in '3'..'9' && national.length in 8..9     // 03-xxxx xxxx, 082-xxx xxx
        return mobileOrTollFree || fixedLine
    }

    /** Separators people write in numbers: any space (no-break spaces too, as in Dart/Python), - ( ) . */
    private fun isSeparator(c: Char) =
        c == '-' || c == '(' || c == ')' || c == '.' ||
            Character.isWhitespace(c) || Character.isSpaceChar(c) || c == '\u0085'

    /** "+", then 8 to 15 ASCII digits, the first not 0. */
    private fun isE164(s: String) =
        s.length in 9..16 && s[0] == '+' && s[1] in '1'..'9' && asciiDigits(s.substring(1))

    /**
     * The number in E.164 (+60...), or null if it cannot be a phone number. The one shared rule:
     * the same as normalizePhone (mobile_app/lib/utils/phone_format.dart) and normalize
     * (backend/app/services/phone_numbers.py); all three are tested on mobile_app/test/phone_formats.txt.
     */
    fun toE164(raw: String?, defaultCountry: String = "60"): String? {
        var s = (raw ?: "").filterNot(::isSeparator)
        s = when {
            s.startsWith("00") -> "+" + s.substring(2)
            s.startsWith("0") -> "+" + defaultCountry + s.substring(1)
            s.startsWith(defaultCountry) && !s.startsWith("+") -> "+$s"
            else -> s
        }
        return if (isE164(s)) s else null
    }

    /**
     * Same number written in different ways ("011-1239 7026", "+60 11 1239 7026", "601112397026").
     * Compared in E.164; short codes (999, 15888) cannot be E.164 and are compared as digits.
     */
    fun sameNumber(a: String, b: String): Boolean {
        val x = toE164(a)
        val y = toE164(b)
        if (x != null || y != null) return x == y
        val c = clean(a)
        return c.length >= 3 && c == clean(b)
    }

    /** What the phone does with a call that is not on a block list. */
    enum class Ring { RING, SILENCE, REJECT }

    /**
     * Settings "Auto-reject high-risk calls" (autoReject) and "Silence high-risk calls" (silence),
     * both off by default. Only HIGH risk (score >= 60) is affected, and never a number the user
     * allowed. Auto-reject wins over silence. canSilence: Android 10+ (setSilenceCall).
     */
    fun ringDecision(risk: Result, flag: Flag, autoReject: Boolean, silence: Boolean, canSilence: Boolean): Ring =
        when {
            risk.score < HIGH || flag == Flag.ALLOWED -> Ring.RING
            autoReject -> Ring.REJECT
            silence && canSilence -> Ring.SILENCE
            else -> Ring.RING
        }

    /** Call log reason for an auto-rejected call ("Blocked:" = blocked by number, voice not analysed). */
    fun autoRejectReason(risk: Result): String =
        "Blocked: auto-rejected, high risk (${risk.score}/100)" +
            if (risk.reasons.isEmpty()) "" else " - " + risk.reasons.joinToString(" ")

    /** Which list the number is on. Blocked wins over reported. */
    fun listed(number: String?, blocked: Set<String>, reported: Set<String>): Listed {
        if (number.isNullOrBlank()) return Listed.NONE
        return when {
            blocked.any { sameNumber(it, number) } -> Listed.BLOCKED
            reported.any { sameNumber(it, number) } -> Listed.REPORTED
            else -> Listed.NONE
        }
    }
}
