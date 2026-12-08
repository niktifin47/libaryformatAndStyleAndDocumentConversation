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
class UnicodeOutputTest {
    @Test
    fun rtlTextIsPreservedOutsidePdfAndReplacedSafelyInPdf() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/rtl.txt")
            ?: throw AssertionError("Missing shared RTL fixture.")
        val source = fixture.bufferedReader(Charsets.UTF_8).use { it.readText().trim() }

        assertEquals(
            "$source\n",
            ApiFormatFix.formatContent(context, source, "md", "md").toString(Charsets.UTF_8),
        )
        val html = ApiFormatFix.formatContent(context, source, "md", "html")
            .toString(Charsets.UTF_8)
        assertTrue("<p>$source</p>" in html)
        val docx = ApiFormatFix.formatContent(context, source, "md", "docx")
        assertEquals(
            "$source\n",
            ApiFormatFix.formatContent(context, docx, "docx", "md").toString(Charsets.UTF_8),
        )

        val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf")
        val extracted = PDDocument.load(ByteArrayInputStream(pdf))
            .use(PDFTextStripper()::getText)
            .trim()
        assertEquals("????? ???????", extracted)
    }
}
