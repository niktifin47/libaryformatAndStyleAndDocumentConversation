package com.niktifin47.apiformatfix

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class MarkdownEscapingTest {
    @Test
    fun nonMarkdownInputEscapesMarkupPunctuationWithoutChangingMarkdownInput() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = javaClass.getResourceAsStream("/markdown-escaping.txt")
            ?: throw AssertionError("Missing Markdown escaping fixture.")
        val text = fixture.bufferedReader(Charsets.UTF_8).use { it.readText().trim() }
        val data = docx(text)
        val expected = "\\*literal\\* \\<tag\\> \\& value\n"

        assertEquals(
            expected,
            ApiFormatFix.formatContent(context, data, "docx", "md").toString(Charsets.UTF_8),
        )
        assertEquals(
            "*intentional*\n",
            ApiFormatFix.formatText("*intentional*", "md", "md"),
        )
    }

    private fun docx(text: String): ByteArray {
        val xml = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:r><w:t>${text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")}</w:t></w:r></w:p>
</w:body></w:document>"""
        return ByteArrayOutputStream().also { output ->
            ZipOutputStream(output).use { zip ->
                zip.putNextEntry(ZipEntry("word/document.xml"))
                zip.write(xml.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
        }.toByteArray()
    }
}
