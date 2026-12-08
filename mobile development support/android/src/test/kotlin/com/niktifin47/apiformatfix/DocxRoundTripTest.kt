package com.niktifin47.apiformatfix

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DocxRoundTripTest {
    @Test
    fun headingsAndListsRoundTripThroughDocxAndHtml() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/docx-roundtrip.md")
            ?: throw AssertionError("Missing shared DOCX round-trip fixture.")
        val source = fixture.bufferedReader(Charsets.UTF_8)
            .use { it.readText().replace("\r\n", "\n") }
        val first = ApiFormatFix.formatContent(context, source, "md", "docx")
        val second = ApiFormatFix.formatContent(context, first, "docx", "docx")
        val markdown = ApiFormatFix.formatContent(context, second, "docx", "md")
            .toString(Charsets.UTF_8)
        val html = ApiFormatFix.formatContent(context, second, "docx", "html")
            .toString(Charsets.UTF_8)

        assertEquals(source, markdown)
        assertTrue("<h1>Summary</h1>" in html)
        assertTrue("<ul>\n<li>Bullet item</li>\n</ul>" in html)
        assertTrue("<ol>\n<li>First item</li>\n<li>Second item</li>\n</ol>" in html)
    }
}
