package com.niktifin47.apiformatfix

import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class UnicodeSequencesTest {
    @Test
    fun combiningMarksAndZwjSequencesSurviveTextHtmlAndDocx() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/unicode-sequences.json")
            ?: throw AssertionError("Missing shared Unicode sequence fixture.")
        val text = org.json.JSONObject(fixture.bufferedReader(Charsets.UTF_8).use { it.readText() })
            .getString("text")

        assertTrue(
            ApiFormatFix.formatContent(context, text, "txt", "md")
                .toString(Charsets.UTF_8).contains(text),
        )
        assertTrue(
            ApiFormatFix.formatContent(context, text, "txt", "html")
                .toString(Charsets.UTF_8).contains(text),
        )
        val docx = ApiFormatFix.formatContent(context, text, "txt", "docx")
        assertTrue(
            ApiFormatFix.formatContent(context, docx, "docx", "md")
                .toString(Charsets.UTF_8).contains(text),
        )
    }
}
