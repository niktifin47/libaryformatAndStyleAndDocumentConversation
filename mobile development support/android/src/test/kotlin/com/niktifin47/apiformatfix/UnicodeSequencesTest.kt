package com.niktifin47.apiformatfix

import org.json.JSONObject
import org.junit.Assert.assertEquals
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
    fun internationalTextSurvivesTextHtmlAndDocxInLogicalOrder() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/unicode-sequences.json")
            ?: throw AssertionError("Missing shared Unicode sequence fixture.")
        val cases = JSONObject(fixture.bufferedReader(Charsets.UTF_8).use { it.readText() })

        for (label in cases.keys()) {
            val text = cases.getString(label)
            val source = text.toByteArray(Charsets.UTF_8)
            assertEquals(
                label,
                "$text\n",
                ApiFormatFix.formatContent(context, source, "txt", "md").toString(Charsets.UTF_8),
            )
            assertTrue(
                label,
                "<p>$text</p>" in
                    ApiFormatFix.formatContent(context, source, "txt", "html").toString(Charsets.UTF_8),
            )
            val docx = ApiFormatFix.formatContent(context, source, "txt", "docx")
            assertEquals(
                label,
                "$text\n",
                ApiFormatFix.formatContent(context, docx, "docx", "md").toString(Charsets.UTF_8),
            )
        }
    }
}
