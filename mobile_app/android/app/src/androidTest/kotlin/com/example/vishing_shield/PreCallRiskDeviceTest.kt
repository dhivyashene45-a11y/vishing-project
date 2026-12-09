package com.example.vishing_shield

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

/**
 * The phone-number rules, run ON the phone (Android's ART and ICU, not the laptop's JVM).
 * The JVM unit tests passed while PreCallRisk crashed on a real call: its regex compiled on the
 * JVM but not on Android. This test loads PreCallRisk on the device and runs the same 28-format
 * table (mobile_app/test/phone_formats.txt) as the Dart, JVM and backend tests.
 *
 * Run (both phones plugged in):  cd mobile_app/android ; ./gradlew :app:connectedDebugAndroidTest
 */
@RunWith(AndroidJUnit4::class)
class PreCallRiskDeviceTest {

    private fun formatCases(): List<Pair<String, String?>> {
        val assets = InstrumentationRegistry.getInstrumentation().context.assets
        return assets.open("phone_formats.txt").bufferedReader().readLines()
            .filter { it.isNotBlank() && !it.startsWith("#") }
            .map { line ->
                val (raw, want) = line.split(" | ", limit = 2).map { it.trim() }
                (if (raw == "<empty>") "" else raw) to (if (want == "-") null else want)
            }
    }

    @Test
    fun sharedFormatTableGivesTheSameE164OnThePhone() {
        val cases = formatCases()
        assertEquals("rows in phone_formats.txt", 28, cases.size)
        for ((raw, want) in cases) assertEquals("raw \"$raw\"", want, PreCallRisk.toE164(raw))
        Log.i("VS", "[VS] device test: ${cases.size} phone formats OK")
    }

    @Test
    fun noBreakSpacesAreSeparatorsToo() {
        // what dialers and copy-paste put between groups: no-break, narrow no-break, figure space
        for (space in listOf(' ', ' ', ' ', '\t')) {
            assertEquals("U+%04X".format(space.code), "+601112397026",
                PreCallRisk.toE164("+60${space}11${space}1239${space}7026"))
        }
    }

    @Test
    fun nonAsciiDigitsAreNotAPhoneNumber() {
        assertEquals(null, PreCallRisk.toE164("+٦٠١١١٢٣٩٧٠٢٦"))  // Arabic-Indic digits
    }

    @Test
    fun blocklistEntryMatchesTheCallerInEveryFormat() {
        val entry = "+601112397026"
        for (caller in listOf("011-1239 7026", "+60 11 1239 7026", "601112397026", "0060 11 1239 7026"))
            assertTrue(caller, PreCallRisk.sameNumber(entry, caller))
        assertEquals(PreCallRisk.Listed.BLOCKED, PreCallRisk.listed("011-1239 7026", setOf(entry), emptySet()))
        assertEquals(PreCallRisk.Listed.NONE, PreCallRisk.listed("011-1239 7027", setOf(entry), emptySet()))
        assertTrue("short codes compare as digits", PreCallRisk.sameNumber("999", "999"))
    }

    @Test
    fun scoresMatchTheUnitTestsOnThePhone() {
        val l = PreCallRisk.Listed.NONE
        assertEquals(15, PreCallRisk.score("012-000 0002", false, false, l).score)       // S02
        assertEquals(15, PreCallRisk.score("03-0000 0003", false, false, l).score)       // S03
        assertEquals(25, PreCallRisk.score("+44 7700 900123", false, false, l).score)    // S04
        assertEquals(40, PreCallRisk.score(null, true, null, l).score)                   // S05
        assertEquals(25, PreCallRisk.score("012-0007", false, false, l).score)           // S07
        assertEquals("low", PreCallRisk.score("1300886688", false, false, l).level)     // toll free
        assertEquals("low", PreCallRisk.score("999", false, false, l).level)            // emergency
    }

    /** Not a check of the app: records on the phone whether the old pattern compiles (it should not). */
    @Test
    fun oldPatternOnThisPhoneForTheRecord() {
        val result = try {
            Regex("(?U)[\\s\\-().]"); "compiles"
        } catch (e: Throwable) {
            "fails: $e"
        }
        Log.i("VS", "[VS] device test: old pattern (?U)[\\s\\-().] $result")
    }
}
