package com.niktifin47.apiformatfix

import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ObjectiveWContractTest {
    @Test
    fun htmlRetainsBrowserHeadingScaleWhileBodySizeHonorsCustomTemplate() {
        val source = "# H1\n\n###### H6"
        val small = ApiFormatFix.formatText(
            source,
            "md",
            "html",
            FormatTemplate("small", "Georgia", 12f, 12f, "navy"),
        )
        val large = ApiFormatFix.formatText(
            source,
            "md",
            "html",
            FormatTemplate("large", "Georgia", 12f, 72f, "navy"),
        )

        assertTrue(small.contains("font-size: 12pt"))
        assertTrue(large.contains("font-size: 12pt"))
        val headingRule = Regex("""h1, h2, h3, h4, h5, h6 \{[^}]+}""")
            .find(small)?.value
            ?: throw AssertionError("Heading CSS rule missing")
        assertTrue(!headingRule.contains("font-size"))
        assertEquals(small, large)
        assertTrue("<h1>H1</h1>" in small && "<h1>H1</h1>" in large)
        assertTrue("<h6>H6</h6>" in small && "<h6>H6</h6>" in large)
    }

    @Test
    fun validExtremeCustomSizesRenderWithoutChangingFixedLayoutPolicy() {
        val context = RuntimeEnvironment.getApplication()
        val source = "# Extreme\n\n- item"
        for (template in listOf(
            FormatTemplate("small", "Arial", 0.5f, 1f, "navy"),
            FormatTemplate("large", "Arial", 72f, 144f, "navy"),
        )) {
            val html = ApiFormatFix.formatContent(context, source, "md", "html", template)
                .toString(Charsets.UTF_8)
            val docx = ApiFormatFix.formatContent(context, source, "md", "docx", template)
            val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf", template)

            assertTrue(html.contains("font-family: Arial"))
            assertEquals(
                "# Extreme\n\n- item\n",
                ApiFormatFix.formatContent(context, docx, "docx", "md")
                    .toString(Charsets.UTF_8),
            )
            assertEquals("%PDF", pdf.take(4).toByteArray().toString(Charsets.US_ASCII))
            assertTrue(
                PDDocument.load(ByteArrayInputStream(pdf)).use(PDFTextStripper()::getText)
                    .contains("Extreme"),
            )
        }
    }

    @Test
    fun emptyAndWhitespaceTextHaveExplicitContainerResults() {
        val context = RuntimeEnvironment.getApplication()
        for (source in listOf("", "   \n\t")) {
            assertEquals("", ApiFormatFix.formatText(source, "md", "md"))
            assertEquals(
                "",
                ApiFormatFix.formatContent(
                    context,
                    source.toByteArray(Charsets.UTF_8),
                    "txt",
                    "md",
                ).toString(Charsets.UTF_8),
            )
            val html = ApiFormatFix.formatText(source, "md", "html")
            assertTrue(html.contains("<body>") && html.contains("</body>"))

            val docx = ApiFormatFix.formatContent(context, source, "md", "docx")
            val docxText = ApiFormatFix.formatContent(context, docx, "docx", "md")
            assertEquals("", docxText.toString(Charsets.UTF_8))

            val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf")
            val pdfText = ApiFormatFix.formatContent(context, pdf, "pdf", "md")
            assertEquals("", pdfText.toString(Charsets.UTF_8))
            PDDocument.load(ByteArrayInputStream(pdf)).use { assertEquals(1, it.numberOfPages) }
        }
    }

    @Test
    fun byteAndTextLimitsReportInputBeforeTextAndPdfPagesBeforeText() {
        val context = RuntimeEnvironment.getApplication()
        val bothExceeded = assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                "éé".toByteArray(Charsets.UTF_8),
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 3, maxTextChars = 1),
            )
        }
        assertTrue(bothExceeded.message!!.contains("maxInputBytes"))

        val textExceeded = assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatText(
                "😀x",
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 5, maxTextChars = 1),
            )
        }
        assertTrue(textExceeded.message!!.contains("maxTextChars"))

        for (output in listOf("docx", "pdf")) {
            ApiFormatFix.formatContent(
                context,
                "😀",
                "md",
                output,
                resourceLimits = ResourceLimits(maxInputBytes = 4, maxTextChars = 1),
            )
            assertThrows(ResourceLimitException::class.java) {
                ApiFormatFix.formatContent(
                    context,
                    "😀x",
                    "md",
                    output,
                    resourceLimits = ResourceLimits(maxInputBytes = 5, maxTextChars = 1),
                )
            }
        }

        val twoPages = PDDocument().use { document ->
            repeat(2) {
                val page = PDPage()
                document.addPage(page)
                PDPageContentStream(document, page).use { stream ->
                    stream.beginText()
                    stream.setFont(PDType1Font.HELVETICA, 12f)
                    stream.newLineAtOffset(50f, 700f)
                    stream.showText("AB")
                    stream.endText()
                }
            }
            ByteArrayOutputStream().also { document.save(it) }.toByteArray()
        }
        val pageExceeded = assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                twoPages,
                "pdf",
                "md",
                resourceLimits = ResourceLimits(maxPdfPages = 1, maxTextChars = 1),
            )
        }
        assertTrue(pageExceeded.message!!.contains("maxPdfPages"))
    }

    @Test
    fun unsupportedFormatsStayGatedAcrossStringInspectionAndCustomOverloads() {
        val context = RuntimeEnvironment.getApplication()
        val template = ApiFormatFix.templates.getValue("formal")
        val supportedErrors = listOf(
            assertThrows(UnsupportedFormatException::class.java) {
                ApiFormatFix.inspectText("<p>x</p>", "html")
            },
            assertThrows(UnsupportedFormatException::class.java) {
                ApiFormatFix.inspectContent(context, "<p>x</p>", "")
            },
            assertThrows(UnsupportedFormatException::class.java) {
                ApiFormatFix.formatText("<p>x</p>", "html", "md", template)
            },
            assertThrows(UnsupportedFormatException::class.java) {
                ApiFormatFix.formatContent(context, "<p>x</p>", "html", "md", template)
            },
        )
        assertTrue(supportedErrors[0].message!!.contains(".md, .cv, and .txt"))
        assertTrue(supportedErrors[1].message!!.contains(".md, .cv, and .txt"))
        assertTrue(
            supportedErrors.drop(2).all {
                it.message!!.contains(".md, .cv, and .txt")
            },
        )

        for (unsupported in listOf("html", "rst", "tex", "rtf", "odt", "")) {
            val capability = ApiFormatFix.getFormatCapabilities()[".${unsupported.trimStart('.')}"]
            if (unsupported.isNotEmpty()) assertTrue(capability?.canRead != true)
            assertThrows(UnsupportedFormatException::class.java) {
                ApiFormatFix.inspectContent(
                    context,
                    "<p>x</p>".toByteArray(Charsets.UTF_8),
                    unsupported,
                )
            }
        }
    }
}
