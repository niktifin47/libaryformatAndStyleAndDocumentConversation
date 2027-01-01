package com.niktifin47.apiformatfix

import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.android.PDFBoxConfig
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
        val expectedHtml = instrumentation.context.assets.open("html-escaping.golden.html")
            .bufferedReader(Charsets.UTF_8)
            .use { it.readText().replace("\r\n", "\n") }
        val hostileHtml = ApiFormatFix.formatContent(context, hostileSource, "md", "html")
            .toString(Charsets.UTF_8)
        assertEquals(expectedHtml, hostileHtml)
        assertFalse(hostileHtml.contains("<script"))

        val utf8Source = "Привет мир 😀 café"
        val utf8Docx = ApiFormatFix.formatContent(context, utf8Source, "txt", "docx")
        val utf8RoundTrip = ApiFormatFix.formatContent(context, utf8Docx, "docx", "md")
            .toString(Charsets.UTF_8)
        assertEquals("$utf8Source\n", utf8RoundTrip)

        val markdownSource = "# Heading\n\nBody line"
        val html = ApiFormatFix.formatContent(context, markdownSource, "md", "html")
            .toString(Charsets.UTF_8)
        val docx = ApiFormatFix.formatContent(context, markdownSource, "md", "docx")
        val docxRoundTrip = ApiFormatFix.formatContent(context, docx, "docx", "md")
            .toString(Charsets.UTF_8)
        val fontLoadLevel = PDFBoxConfig.getFontLoadLevel()
        val pdf = ApiFormatFix.formatContent(context, markdownSource, "md", "pdf")
        assertEquals(fontLoadLevel, PDFBoxConfig.getFontLoadLevel())
        val pdfRoundTrip = ApiFormatFix.formatContent(context, pdf, "pdf", "md")
            .toString(Charsets.UTF_8)
        assertEquals(fontLoadLevel, PDFBoxConfig.getFontLoadLevel())
        assertTrue(html.contains("<h1>Heading</h1>"))
        assertEquals("$markdownSource\n", docxRoundTrip)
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
            assertEquals(expectedHtml, fileOutput)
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
