package com.niktifin47.apiformatfix

import org.junit.Assert.assertTrue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream
import javax.xml.parsers.DocumentBuilderFactory

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DocxStyleFidelityTest {
    @Test
    fun docxRejectsInvalidXmlRatherThanReplacingOrEmittingInvalidText() {
        val context = RuntimeEnvironment.getApplication()
        for (invalid in listOf('\u0000', '\u0001', '\u000B', '\u001F', '\uD800', '\uDC00', '\uFFFE', '\uFFFF')) {
            val source = "A${invalid}B"
            for (custom in listOf(false, true)) {
                val error = assertThrows(DocumentParseException::class.java) {
                    if (custom) {
                        ApiFormatFix.formatContent(
                            context, source, "txt", "docx", ApiFormatFix.templates.getValue("formal"),
                        )
                    } else {
                        ApiFormatFix.formatContent(context, source, "txt", "docx")
                    }
                }
                assertTrue(error.message!!.contains("DOCX"))
                assertTrue(error.message!!.contains("U+"))
            }
            if (!Character.isSurrogate(invalid)) {
                assertThrows(DocumentParseException::class.java) {
                    ApiFormatFix.formatContent(
                        context, source.toByteArray(Charsets.UTF_8), "txt", "docx",
                    )
                }
            }
        }
    }

    @Test
    fun explicitCleanupRunsBeforeDocxXmlValidationWithoutChangingBlockMeaning() {
        val context = RuntimeEnvironment.getApplication()
        val source = "\uD800# Not a heading\n\nA\u0000B\uDC00"
        val data = ApiFormatFix.formatContent(
            context, source, "txt", "docx", removeHiddenCharacters = true,
        )
        val html = ApiFormatFix.formatContent(context, data, "docx", "html").toString(Charsets.UTF_8)
        assertTrue("<p># Not a heading</p>" in html)
        assertTrue("<p>AB</p>" in html)
        assertTrue("<h1>" !in html)
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(
                context, "A\uFFFEB", "txt", "docx", removeHiddenCharacters = true,
            )
        }
    }

    @Test
    fun docxTextIsValidXmlAndPreservesUnicode() {
        val source = "Valid \t text \uD83D\uDE00 e\u0301 \uD7FF \uE000 \uFFFD \uD800\uDC00 \uDBFF\uDFFF"
        val data = ApiFormatFix.formatContent(
            RuntimeEnvironment.getApplication(), source, "txt", "docx",
        )
        var documentText: String? = null
        ZipInputStream(ByteArrayInputStream(data)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val bytes = zip.readBytes()
                if (entry.name.endsWith(".xml") || entry.name.endsWith(".rels")) {
                    val factory = DocumentBuilderFactory.newInstance()
                    factory.isNamespaceAware = true
                    val xml = factory.newDocumentBuilder().parse(ByteArrayInputStream(bytes))
                    if (entry.name == "word/document.xml") {
                        documentText = xml.getElementsByTagNameNS(
                            "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "t",
                        ).item(0).textContent
                    }
                }
            }
        }
        assertEquals(source, documentText)
    }

    @Test
    fun stringDocxConversionKeepsLimitsBeforeCleanup() {
        val context = RuntimeEnvironment.getApplication()
        val source = "A\u2066\uD83D\uDE00"
        val limits = ResourceLimits(
            maxInputBytes = source.toByteArray(Charsets.UTF_8).size.toLong(),
            maxTextChars = 3,
        )
        val cleaned = ApiFormatFix.formatContent(
            context, source, "txt", "docx", resourceLimits = limits, removeHiddenCharacters = true,
        )
        assertEquals(
            "A\uD83D\uDE00\n",
            ApiFormatFix.formatContent(context, cleaned, "docx", "md").toString(Charsets.UTF_8),
        )
        for (tooSmall in listOf(
            limits.copy(maxInputBytes = limits.maxInputBytes!! - 1),
            limits.copy(maxTextChars = 2),
        )) {
            assertThrows(ResourceLimitException::class.java) {
                ApiFormatFix.formatContent(
                    context, source, "txt", "docx",
                    resourceLimits = tooSmall, removeHiddenCharacters = true,
                )
            }
        }
    }

    @Test
    fun docxPreservesCustomFontFamilySizeAndTextColors() {
        val context = RuntimeEnvironment.getApplication()
        val template = FormatTemplate("custom", "Inter", 12.5f, 18f, "custom")
        val colors = FormatColorScheme("custom", "#112233", "#445566", "#778899")
        val data = ApiFormatFix.formatContent(
            context,
            "# Heading\n\n**Strong**",
            "md",
            "docx",
            template,
            colors,
        )
        var styles = ""
        var document = ""
        ZipInputStream(ByteArrayInputStream(data)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val content = zip.readBytes().toString(Charsets.UTF_8)
                when (entry.name) {
                    "word/styles.xml" -> styles = content
                    "word/document.xml" -> document = content
                }
            }
        }

        assertTrue(styles.contains("""w:ascii="Inter" w:hAnsi="Inter""""))
        assertTrue(styles.contains("""<w:color w:val="112233"/><w:sz w:val="25"/>"""))
        assertTrue(styles.contains("""<w:color w:val="445566"/><w:sz w:val="36"/>"""))
        assertTrue(document.contains("""<w:b/><w:color w:val="778899"/>"""))
    }
}
