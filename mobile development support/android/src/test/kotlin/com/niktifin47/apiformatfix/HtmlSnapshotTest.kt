package com.niktifin47.apiformatfix

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HtmlSnapshotTest {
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
