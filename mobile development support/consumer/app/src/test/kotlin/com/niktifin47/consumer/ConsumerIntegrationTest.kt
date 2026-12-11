package com.niktifin47.consumer

import com.niktifin47.apiformatfix.ApiFormatFix
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ConsumerIntegrationTest {
    @Test
    fun localModuleConvertsDocumentsWithTransitivePdfDependency() {
        val context = RuntimeEnvironment.getApplication()
        val source = "# Consumer\n\nA local-module conversion."
        val docx = ApiFormatFix.formatContent(context, source, "md", "docx")
        val html = ApiFormatFix.formatContent(context, docx, "docx", "html").toString(Charsets.UTF_8)
        assertTrue("<h1>Consumer</h1>" in html)
        val pdf = ApiFormatFix.formatContent(context, docx, "docx", "pdf")
        assertEquals("%PDF", pdf.take(4).toByteArray().toString(Charsets.US_ASCII))
        val text = ApiFormatFix.formatContent(context, pdf, "pdf", "md").toString(Charsets.UTF_8)
        assertTrue("Consumer" in text)
        assertTrue("A local\\-module conversion\\." in text)
    }
}
