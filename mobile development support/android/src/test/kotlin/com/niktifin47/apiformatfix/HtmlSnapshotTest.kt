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
class HtmlSnapshotTest {
    @Test
    fun hostileTextRemainsTextInEveryHtmlBlock() {
        val text = """<script data-x="'">sentinel</script> & &lt;img&gt; "quotes" 'apostrophe'"""
        val escaped = "&lt;script data-x=&quot;&#x27;&quot;&gt;sentinel&lt;/script&gt; " +
            "&amp; &amp;lt;img&amp;gt; &quot;quotes&quot; &#x27;apostrophe&#x27;"
        val source = "# $text\n\n$text\n\n- $text\n\n1. $text"
        val html = ApiFormatFix.formatText(source, "md", "html")
        val body = html.substringAfter("<body>\n").substringBefore("\n</body>")
        assertEquals(
            "<h1>$escaped</h1>\n<p>$escaped</p>\n<ul>\n<li>$escaped</li>\n</ul>\n" +
                "<ol>\n<li>$escaped</li>\n</ol>",
            body,
        )
        assertTrue("<script" !in body)
        assertEquals(
            html,
            ApiFormatFix.formatContent(RuntimeEnvironment.getApplication(), source, "md", "html")
                .toString(Charsets.UTF_8),
        )
    }

    @Test
    fun htmlEscapingMatchesSharedGoldenSnapshot() {
        val context = RuntimeEnvironment.getApplication()
        val sourceFixture = javaClass.getResourceAsStream("/html-escaping.md")
            ?: throw AssertionError("Missing HTML source fixture.")
        val source = sourceFixture.bufferedReader(Charsets.UTF_8)
            .use { it.readText().trim() }
        val expectedFixture = javaClass.getResourceAsStream("/html-escaping.golden.html")
            ?: throw AssertionError("Missing HTML golden fixture.")
        val expected = expectedFixture.bufferedReader(Charsets.UTF_8)
            .use { it.readText().replace("\r\n", "\n") }
        val actual = ApiFormatFix.formatContent(context, source, "md", "html")
            .toString(Charsets.UTF_8)

        assertEquals(expected, actual)
    }
}
