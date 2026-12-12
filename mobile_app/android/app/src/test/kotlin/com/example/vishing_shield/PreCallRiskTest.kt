package com.example.vishing_shield

import com.example.vishing_shield.PreCallRisk.Listed
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/**
 * Labelled scenario profiles for the SIM pre-call risk. The numbers are synthetic placeholders
 * (UK +44 7700 900xxx and US +1 202 555 01xx are ranges kept for fiction); none is a real scam
 * number. Writes build/precall_risk_results.md, which is copied into docs/chapter4_results.md.
 */
class PreCallRiskTest {
    data class Case(
        val id: String, val profile: String, val number: String?, val hidden: Boolean,
        val inContacts: Boolean?, val listed: Listed, val expectedScore: Int, val expectedLevel: String,
        val flag: PreCallRisk.Flag = PreCallRisk.Flag.NONE,
    )

    private val scenarios =
        listOf(
            Case("S01", "Saved contact, Malaysian mobile", "+60 12-000 0001", false, true, Listed.NONE, 0, "low"),
            Case("S02", "Unknown Malaysian mobile", "012-000 0002", false, false, Listed.NONE, 15, "low"),
            Case("S03", "Unknown Malaysian landline (KL)", "03-0000 0003", false, false, Listed.NONE, 15, "low"),
            Case("S04", "Unknown foreign mobile (UK)", "+44 7700 900123", false, false, Listed.NONE, 25, "low"),
            Case("S05", "Hidden / withheld number", null, true, null, Listed.NONE, 40, "medium"),
            Case("S06", "Unknown, too many digits for Malaysia", "+60 12-000 0000 0006", false, false, Listed.NONE, 25, "low"),
            Case("S07", "Unknown, too few digits for Malaysia", "012-0007", false, false, Listed.NONE, 25, "low"),
            Case("S08", "Unknown Malaysian mobile you reported", "+60 12-000 0008", false, false, Listed.REPORTED, 60, "high"),
            Case("S09", "Unknown foreign number you reported (US)", "+1 202 555 0109", false, false, Listed.REPORTED, 70, "high"),
            Case("S10", "Unknown, unusual format, reported", "+60 12-000 0000 0010", false, false, Listed.REPORTED, 70, "high"),
            Case("S11", "Number you blocked (rejected)", "012-000 0011", false, false, Listed.BLOCKED, 60, "high"),
            Case("S12", "Saved contact that you reported", "012-000 0012", false, true, Listed.REPORTED, 45, "medium"),
            Case("S13", "Contacts not checked, Malaysian mobile", "012-000 0013", false, null, Listed.NONE, 0, "low"),
            Case("S14", "Contacts not checked, foreign number", "+44 7700 900014", false, null, Listed.NONE, 10, "low"),
            Case("S15", "Unknown foreign number via 00 prefix", "0044 7700 900015", false, false, Listed.NONE, 25, "low"),
            Case("S16", "Hidden caller ID shown as empty string", "", false, null, Listed.NONE, 40, "medium"),
            Case("S17", "Unknown number on the investigator blocklist (rejected)", "012-000 0017", false, false, Listed.NONE, 75, "high", PreCallRisk.Flag.FLAGGED),
            Case("S18", "Blocklisted number the user allowed (rings, warned)", "012-000 0018", false, false, Listed.NONE, 75, "high", PreCallRisk.Flag.ALLOWED),
            Case("S19", "Saved contact on the investigator blocklist", "012-000 0019", false, true, Listed.NONE, 60, "high", PreCallRisk.Flag.FLAGGED),
            Case("S20", "Foreign number on the investigator blocklist", "+44 7700 900020", false, false, Listed.NONE, 85, "high", PreCallRisk.Flag.FLAGGED),
        )

    /** Official hotlines as I know them (not re-checked on the websites), as unknown callers. */
    private val hotlines = listOf(
        "Maybank customer care" to "1300886688",
        "CIMB customer care" to "+60362047788",
        "Public Bank customer care" to "03-2177 3555",
        "RHB customer care" to "03-9206 8118",
        "Hong Leong Bank customer care" to "03-7626 8899",
        "Bank Negara Malaysia BNMTELELINK" to "1-300-88-5465",
        "National Scam Response Centre (NSRC)" to "997",
        "Police / ambulance emergency" to "999",
    )

    @Test
    fun scenarioProfilesGetTheExpectedLevel() {
        val rows = mutableListOf<String>()
        var correct = 0
        for (c in scenarios) {
            val r = PreCallRisk.score(c.number, c.hidden, c.inContacts, c.listed, c.flag)
            val ok = r.score == c.expectedScore && r.level == c.expectedLevel
            if (ok) correct++
            rows += "| ${c.id} | ${c.profile} | ${c.number?.ifEmpty { "(empty)" } ?: "(hidden)"} | " +
                "${c.expectedLevel} | ${r.level} (${r.score}) | ${if (ok) "Pass" else "FAIL"} | ${r.reasons.joinToString(" ")} |"
        }
        val hotlineRows = hotlines.map { (name, number) ->
            val r = PreCallRisk.score(number, false, false, Listed.NONE)
            "| $name | $number | ${r.level} (${r.score}) | ${if (r.level != "high") "Pass" else "FAIL"} | ${r.reasons.joinToString(" ")} |"
        }
        File("build").mkdirs()
        File("build/precall_risk_results.md").writeText(
            "| ID | Profile | Number | Expected | Got (score) | Result | Reasons |\n|---|---|---|---|---|---|---|\n" +
                rows.joinToString("\n") +
                "\n\nScenario profiles: $correct of ${scenarios.size} at the expected level.\n\n" +
                "| Hotline (as an unknown caller) | Number | Got (score) | Not High | Reasons |\n|---|---|---|---|---|\n" +
                hotlineRows.joinToString("\n") + "\n"
        )
        for (c in scenarios) {
            val r = PreCallRisk.score(c.number, c.hidden, c.inContacts, c.listed, c.flag)
            assertEquals(c.id, c.expectedScore, r.score)
            assertEquals(c.id, c.expectedLevel, r.level)
        }
    }

    @Test
    fun officialHotlinesAreNeverHigh() {
        for ((name, number) in hotlines) {
            val r = PreCallRisk.score(number, false, false, Listed.NONE)
            assertNotEquals(name, "high", r.level)
            assertEquals("$name has a normal Malaysian format", 15, r.score)
        }
    }

    @Test
    fun sameNumberInDifferentFormats() {
        assertTrue(PreCallRisk.sameNumber("012-345 6789", "+60123456789"))
        assertTrue(PreCallRisk.sameNumber("0060123456789", "60123456789"))
        assertTrue(!PreCallRisk.sameNumber("0123456789", "0123456788"))
        assertTrue(!PreCallRisk.sameNumber("+44 7700 900123", "+60 7700 900123"))
        assertEquals(Listed.BLOCKED, PreCallRisk.listed("+60123456789", setOf("012-345 6789"), setOf("012-345 6789")))
        assertEquals(Listed.REPORTED, PreCallRisk.listed("+60123456789", emptySet(), setOf("0123456789")))
        assertEquals(Listed.NONE, PreCallRisk.listed(null, setOf("012"), emptySet()))
        assertTrue(PreCallRisk.sameNumber("999", "999"))            // short codes: compared as digits
    }

    /** mobile_app/test/phone_formats.txt: the same table the Dart and backend tests read. */
    private fun formatCases(): List<Pair<String, String?>> {
        val file = listOf("../../test/phone_formats.txt", "../test/phone_formats.txt", "test/phone_formats.txt")
            .map { File(it) }.first { it.exists() }
        return file.readLines().filter { it.isNotBlank() && !it.startsWith("#") }.map { line ->
            val i = line.lastIndexOf('|')
            val raw = line.substring(0, i).trim()
            val want = line.substring(i + 1).trim()
            (if (raw == "<empty>") "" else raw) to (if (want == "-") null else want)
        }
    }

    @Test
    fun sharedFormatTableGivesTheSameE164AsDartAndTheBackend() {
        val cases = formatCases()
        assertTrue(cases.size > 20)
        for ((raw, want) in cases) assertEquals("raw \"$raw\"", want, PreCallRisk.toE164(raw))
        assertEquals("+601112397026", PreCallRisk.toE164("+60\u00a011\u00a01239\u00a07026"))
    }

    @Test
    fun blocklistEntryMatchesTheCallerInEveryFormat() {
        for ((raw, want) in formatCases()) {
            assertEquals("raw \"$raw\"", want == "+601112397026", PreCallRisk.sameNumber("+601112397026", raw))
        }
        // flagged number: High with the reason, whatever format Android gives the caller ID in
        val r = PreCallRisk.score("011-1239 7026", false, false, Listed.NONE, PreCallRisk.Flag.FLAGGED)
        assertEquals("high", r.level)
        assertTrue(r.reasons.contains("Flagged by investigator."))
    }

    // ---------------------------------------------------- "Auto-reject high-risk calls"
    private val high = PreCallRisk.score("+44 7700 900123", false, false, Listed.REPORTED)   // 70
    private val medium = PreCallRisk.score(null, true, null, Listed.NONE)                    // 40
    private val atThreshold = PreCallRisk.score("012-000 0008", false, false, Listed.REPORTED)  // 60

    @Test
    fun autoRejectOffNeverRejects() {
        val ring = PreCallRisk.ringDecision(high, PreCallRisk.Flag.NONE, autoReject = false, silence = false, canSilence = true)
        assertEquals(PreCallRisk.Ring.RING, ring)
        assertEquals(PreCallRisk.Ring.SILENCE,     // off: the existing "Silence" switch still works
            PreCallRisk.ringDecision(high, PreCallRisk.Flag.NONE, autoReject = false, silence = true, canSilence = true))
    }

    @Test
    fun autoRejectOnRejectsScore60AndAbove() {
        assertEquals(70, high.score)
        assertEquals(60, atThreshold.score)
        for (r in listOf(high, atThreshold)) {
            assertEquals(PreCallRisk.Ring.REJECT,
                PreCallRisk.ringDecision(r, PreCallRisk.Flag.NONE, autoReject = true, silence = false, canSilence = true))
            assertEquals(PreCallRisk.Ring.REJECT,   // wins over silence, and works below Android 10
                PreCallRisk.ringDecision(r, PreCallRisk.Flag.NONE, autoReject = true, silence = true, canSilence = false))
        }
    }

    @Test
    fun autoRejectOnLetsMediumLowAndAllowedNumbersRing() {
        assertEquals(40, medium.score)
        assertEquals(PreCallRisk.Ring.RING,
            PreCallRisk.ringDecision(medium, PreCallRisk.Flag.NONE, autoReject = true, silence = true, canSilence = true))
        val allowed = PreCallRisk.score("012-000 0018", false, false, Listed.NONE, PreCallRisk.Flag.ALLOWED)
        assertEquals("high", allowed.level)
        assertEquals(PreCallRisk.Ring.RING,
            PreCallRisk.ringDecision(allowed, PreCallRisk.Flag.ALLOWED, autoReject = true, silence = true, canSilence = true))
    }

    @Test
    fun autoRejectReasonSaysWhyAndCountsAsBlocked() {
        val reason = PreCallRisk.autoRejectReason(high)
        assertTrue(reason, reason.startsWith("Blocked: auto-rejected, high risk (70/100) - "))
        assertTrue(reason, reason.contains("Foreign number") && reason.contains("You reported this number"))
    }
}
