package com.niktifin47.apiformatfix

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.util.UUID
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ConversionCompatibilityInstrumentedTest {
    @Test
    fun apiCompatibilityCasesCoverAssetsUtf8FileIoAndRendererDifferences() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        Log.i(
            TAG,
            "sdk=${android.os.Build.VERSION.SDK_INT} model=${android.os.Build.MODEL} " +
                "abi=${android.os.Build.SUPPORTED_ABIS.firstOrNull()}",
        )

        val hostileSource = instrumentation.context.assets.open("html-escaping.md")
            .bufferedReader(Charsets.UTF_8)
            .use { it.readText().trim() }
        val hostileHtml = ApiFormatFix.formatContent(context, hostileSource, "md", "html")
            .toString(Charsets.UTF_8)
        assertTrue(hostileHtml.contains("&lt;script"))
        assertFalse(hostileHtml.contains("<script data-unsafe"))

        val utf8Source = "Привет мир 😀 café"
        val utf8Docx = ApiFormatFix.formatContent(context, utf8Source, "txt", "docx")
        val utf8RoundTrip = ApiFormatFix.formatContent(context, utf8Docx, "docx", "txt")
            .toString(Charsets.UTF_8)
            .trimEnd()
        assertEquals(utf8Source, utf8RoundTrip)

        val markdownSource = "# Heading\n\nBody line"
        val html = ApiFormatFix.formatContent(context, markdownSource, "md", "html")
            .toString(Charsets.UTF_8)
        val docx = ApiFormatFix.formatContent(context, markdownSource, "md", "docx")
        val docxRoundTrip = ApiFormatFix.formatContent(context, docx, "docx", "md")
            .toString(Charsets.UTF_8)
        val pdf = ApiFormatFix.formatContent(context, markdownSource, "md", "pdf")
        val pdfRoundTrip = ApiFormatFix.formatContent(context, pdf, "pdf", "md")
            .toString(Charsets.UTF_8)
        assertTrue(html.contains("<h1>Heading</h1>"))
        assertTrue(docxRoundTrip.contains("# Heading"))
        assertTrue(pdfRoundTrip.contains("Heading"))
        assertTrue(pdfRoundTrip.contains("Body line"))

        val directory = File(context.cacheDir, "compatibility-${UUID.randomUUID()}")
        assertTrue(directory.mkdir())
        val input = File(directory, "input.md")
        val output = File(directory, "output.html")
        try {
            input.writeText(hostileSource, Charsets.UTF_8)
            ApiFormatFix.formatFile(context, input, output)
            val fileOutput = output.readText(Charsets.UTF_8)
            assertTrue(fileOutput.contains("&lt;script"))
            assertFalse(fileOutput.contains("<script data-unsafe"))
            assertEquals(setOf("input.md", "output.html"), directory.list()!!.toSet())
        } finally {
            if (input.exists()) assertTrue(input.delete())
            if (output.exists()) assertTrue(output.delete())
            assertTrue(directory.delete())
        }
    }

    private companion object {
        const val TAG = "ConversionCompatTest"
    }
}
