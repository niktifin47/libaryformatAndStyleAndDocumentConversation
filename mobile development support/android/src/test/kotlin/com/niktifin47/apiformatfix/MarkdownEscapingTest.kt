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
    fun markdownBlockTransitionsCoverHeadingsListsParagraphsAndTerminalNewlines() {
        val cases = listOf(
            "heading to paragraph" to "# Title\nBody\n",
            "paragraph to heading" to "Body\n# Title\n",
            "list after paragraph" to "Body\n- Item\n",
            "ordered list after heading" to "# Title\n3. Three\n4. Four\n",
            "adjacent bullet types" to "- First\n* Second\n+ Third\n",
            "adjacent list kinds" to "- Bullet\n1. First\n2. Second\n- Again\n",
            "terminal lf" to "# Title\n\nParagraph\n",
            "terminal crlf" to "# Title\r\n\r\nParagraph\r\n",
            "terminal cr" to "# Title\r\n\rParagraph\r",
        )
        val expected = listOf(
            "# Title\n\nBody\n",
            "Body\n\n# Title\n",
            "Body\n\n- Item\n",
            "# Title\n\n1. Three\n2. Four\n",
            "- First\n- Second\n- Third\n",
            "- Bullet\n\n1. First\n2. Second\n\n- Again\n",
            "# Title\n\nParagraph\n",
            "# Title\n\nParagraph\n",
            "# Title\n\nParagraph\n",
        )

        cases.zip(expected).forEach { (case, markdown) ->
            val (_, source) = case
            assertEquals(case.first, markdown, ApiFormatFix.formatText(source, "md", "md"))
        }
    }

    @Test
    fun markdownDelimiterBranchesRemainBoundedAndIntentionallyLimited() {
        val cases = listOf(
            "###### Six" to "###### Six\n",
            "####### Not a heading" to "####### Not a heading\n",
            "# Closing hashes #" to "# Closing hashes\n",
            "- Dash item" to "- Dash item\n",
            "* Star item" to "- Star item\n",
            "+ Plus item" to "- Plus item\n",
            "12) Parenthesis item" to "1. Parenthesis item\n",
            "12. Dot item" to "1. Dot item\n",
        )

        cases.forEach { (source, expected) ->
            assertEquals(source, expected, ApiFormatFix.formatText(source, "md", "md"))
        }
    }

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
