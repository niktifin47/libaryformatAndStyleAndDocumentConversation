package com.niktifin47.apiformatfix

import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PdfUnicodeTest {
    @Test
    fun mixedSupportedAndUnsupportedGlyphsPreserveNeighboringText() {
        val context = RuntimeEnvironment.getApplication()
        val source = "A😀B\u200dC\u0301 D\u0007E Привет F"
        val pdf = ApiFormatFix.formatContent(context, source, "txt", "pdf")
        val extracted = PDDocument.load(ByteArrayInputStream(pdf))
            .use(PDFTextStripper()::getText)
            .trim()

        for (neighbor in listOf("A", "B", "C", "D", "E", "F")) {
            assertTrue(extracted.contains(neighbor))
        }
        assertTrue(extracted.contains("?"))
        assertTrue(!extracted.contains("Привет"))
    }

    @Test
    fun unsupportedUnicodeIsReplacedInsteadOfFailingPdfOutput() {
        val context = RuntimeEnvironment.getApplication()
        val pdf = ApiFormatFix.formatContent(context, "Привет 😀", "md", "pdf")
        val extracted = PDDocument.load(ByteArrayInputStream(pdf))
            .use(PDFTextStripper()::getText)
            .trim()

        assertEquals("?????? ?", extracted)
    }

    @Test
    fun pdfUnicodeOutputMatchesSharedTextExtractionFixture() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/pdf-unicode.txt")
            ?: throw AssertionError("Missing shared PDF Unicode fixture.")
        val source = fixture.bufferedReader(Charsets.UTF_8).use { it.readText().trim() }
        val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf")
        val extracted = PDDocument.load(ByteArrayInputStream(pdf))
            .use(PDFTextStripper()::getText)
            .trim()

        assertEquals(source, extracted)
    }
}
