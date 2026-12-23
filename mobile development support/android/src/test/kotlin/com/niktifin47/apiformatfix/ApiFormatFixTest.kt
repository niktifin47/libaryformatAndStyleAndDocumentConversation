package com.niktifin47.apiformatfix

import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.encryption.AccessPermission
import com.tom_roush.pdfbox.pdmodel.encryption.StandardProtectionPolicy
import com.tom_roush.pdfbox.text.PDFTextStripper
import org.json.JSONObject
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
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketException
import java.nio.file.Files
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ApiFormatFixTest {
    @Test
    fun formatCapabilitiesDescribeAndroidInputAndOutputFormats() {
        val capabilities = ApiFormatFix.getFormatCapabilities()

        assertEquals(
            setOf(".md", ".cv", ".txt", ".docx", ".pdf"),
            capabilities.filterValues { it.canRead }.keys,
        )
        assertEquals(
            setOf(".md", ".cv", ".html", ".docx", ".pdf"),
            capabilities.filterValues { it.canWrite }.keys,
        )
        assertEquals(
            FormatCapability(".html", canRead = false, canWrite = true),
            capabilities[".html"],
        )
        assertThrows(UnsupportedOperationException::class.java) {
            (capabilities as MutableMap)[".custom"] =
                FormatCapability(".custom", canRead = true, canWrite = true)
        }
    }

    @Test
    fun textFormattingEscapesInputAndAppliesPreset() {
        val html = ApiFormatFix.formatText(
            "# <script>alert(1)</script>\n\n**Safe**",
            "md",
            "html",
            preset = "friendly",
        )

        assertTrue("<script>" !in html)
        assertTrue("&lt;script&gt;" in html)
        assertTrue("#00695c" in html)
        assertTrue("<strong>Safe</strong>" in html)
    }

    @Test
    fun docxBytesRoundTripThroughMarkdown() {
        val context = RuntimeEnvironment.getApplication()
        val source = "# Summary\n\n- First item"
        val docx = ApiFormatFix.formatContent(context, source, "md", "docx")
        val markdown = ApiFormatFix.formatContent(context, docx, "docx", "md")
            .toString(Charsets.UTF_8)

        assertTrue(docx.take(2).toByteArray().contentEquals(byteArrayOf(0x50, 0x4b)))
        assertEquals("# Summary\n\n- First item\n", markdown)
    }

    @Test
    fun docxOutputEscapesMarkupAndPreservesText() {
        val context = RuntimeEnvironment.getApplication()
        val source = """<script>alert(1)</script> & "quoted" 'apostrophe' café"""
        val docx = ApiFormatFix.formatContent(context, source, "md", "docx")
        var documentXml: String? = null
        ZipInputStream(ByteArrayInputStream(docx)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val content = zip.readBytes()
                if (entry.name == "word/document.xml") {
                    documentXml = content.toString(Charsets.UTF_8)
                }
            }
        }

        assertTrue("&lt;script&gt;alert(1)&lt;/script&gt;" in documentXml.orEmpty())
        assertTrue("&amp;" in documentXml.orEmpty())
        assertTrue("<script>" !in documentXml.orEmpty())
        assertEquals(
            """\<script\>alert\(1\)\<\/script\> \& \"quoted\" \'apostrophe\' café""" + "\n",
            ApiFormatFix.formatContent(context, docx, "docx", "md").toString(Charsets.UTF_8),
        )
    }

    @Test
    fun docxNumberingPreservesOrderBulletsAndRestarts() {
        val context = RuntimeEnvironment.getApplication()
        val numberedItem = { text: String, numberId: Int ->
            """<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="$numberId"/></w:numPr></w:pPr><w:r><w:t>$text</w:t></w:r></w:p>"""
        }
        val body = numberedItem("First", 7) +
            numberedItem("Second", 7) +
            numberedItem("Bullet", 8) +
            numberedItem("Restarted", 9) +
            numberedItem("Started at four", 10)
        val numbering = """<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/></w:lvl></w:abstractNum>
            <w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>
            <w:num w:numId="7"><w:abstractNumId w:val="0"/></w:num>
            <w:num w:numId="8"><w:abstractNumId w:val="1"/></w:num>
            <w:num w:numId="9"><w:abstractNumId w:val="0"/></w:num>
            <w:num w:numId="10"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="4"/>
                <w:lvl w:ilvl="0"><w:start w:val="2"/><w:numFmt w:val="decimal"/></w:lvl>
            </w:lvlOverride></w:num>
        </w:numbering>"""
        val source = docxWithDocumentXml(
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>$body</w:body></w:document>""",
            numbering,
        )
        val markdown = ApiFormatFix.formatContent(context, source, "docx", "md")
            .toString(Charsets.UTF_8)
        assertEquals(
            "1. First\n2. Second\n\n- Bullet\n\n1. Restarted\n\n4. Started at four\n",
            markdown,
        )
        val html = ApiFormatFix.formatContent(context, source, "docx", "html")
            .toString(Charsets.UTF_8)
        assertTrue("<ol>\n<li>First</li>\n<li>Second</li>\n</ol>" in html)
        assertTrue("<ul>\n<li>Bullet</li>\n</ul>" in html)
        assertTrue("<ol>\n<li>Restarted</li>\n</ol>" in html)
        assertTrue("""<ol start="4">
<li>Started at four</li>
</ol>""" in html)

        val renderedDocx = ApiFormatFix.formatContent(context, source, "docx", "docx")
        val roundTrip = ApiFormatFix.formatContent(context, renderedDocx, "docx", "md")
            .toString(Charsets.UTF_8)
        assertEquals(markdown, roundTrip)

        val pdf = ApiFormatFix.formatContent(context, source, "docx", "pdf")
        val pdfText = PDDocument.load(ByteArrayInputStream(pdf)).use(PDFTextStripper()::getText)
        assertTrue("1. Restarted" in pdfText)
        assertTrue("4. Started at four" in pdfText)

        for (hidden in listOf("", "\u2066")) {
            val cleanupSource = docxWithDocumentXml(
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${body.replace("First", "Fi${hidden}rst")}</w:body></w:document>""",
                numbering,
            )
            for (format in listOf("md", "html", "docx", "pdf")) {
                val cleaned = ApiFormatFix.formatContent(
                    context, cleanupSource, "docx", format, removeHiddenCharacters = true,
                )
                val actual = when (format) {
                    "docx" -> ApiFormatFix.formatContent(context, cleaned, "docx", "md")
                        .toString(Charsets.UTF_8)
                    "pdf" -> PDDocument.load(ByteArrayInputStream(cleaned))
                        .use(PDFTextStripper()::getText)
                    else -> cleaned.toString(Charsets.UTF_8)
                }
                val expected = when (format) {
                    "html" -> html
                    "pdf" -> pdfText
                    else -> markdown
                }
                assertEquals("Cleanup must preserve $format list starts and groups", expected, actual)
            }
        }
    }

    @Test
    fun docxHeadingOverflowHasContextAndPreservesItsCause() {
        val context = RuntimeEnvironment.getApplication()
        fun heading(style: String): ByteArray = docxWithDocumentXml(
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:pPr><w:pStyle w:val="$style"/></w:pPr><w:r><w:t>Title</w:t></w:r></w:p></w:body></w:document>""",
        )
        for ((style, expected) in mapOf(
            "Heading2" to "## Title\n",
            "Heading99" to "###### Title\n",
            "CustomTitle" to "Title\n",
        )) {
            assertEquals(
                expected,
                ApiFormatFix.formatContent(context, heading(style), "docx", "md")
                    .toString(Charsets.UTF_8),
            )
        }
        val error = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, heading("Heading2147483648"), "docx", "md")
        }
        assertTrue(error.message!!.contains("DOCX"))
        assertTrue(error.cause is NumberFormatException)
    }

    @Test(timeout = 15000)
    fun docxXmlDoesNotResolveExternalEntitiesOrFetchExternalDtds() {
        val context = RuntimeEnvironment.getApplication()
        val sentinel = Files.createTempFile("docx-entity-", ".txt")
        Files.write(sentinel, "LOCAL_SENTINEL_NOT_DOCUMENT_TEXT".toByteArray(Charsets.UTF_8))
        val requests = AtomicInteger()
        val server = ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))
        val executor = Executors.newSingleThreadExecutor()
        val responder = executor.submit {
            try {
                while (!server.isClosed) {
                    server.accept().use { socket ->
                        requests.incrementAndGet()
                        socket.getOutputStream().write(
                            "HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                                .toByteArray(Charsets.US_ASCII),
                        )
                    }
                }
            } catch (error: SocketException) {
                if (!server.isClosed) throw error
            }
        }
        try {
            val namespace = """xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main""""
            val safeDocument = """<w:document $namespace><w:body><w:p><w:r><w:t>Safe</w:t></w:r></w:p></w:body></w:document>"""
            val network = "http://127.0.0.1:${server.localPort}/sentinel"
            for ((part, root) in mapOf(
                "word/document.xml" to "document",
                "word/numbering.xml" to "numbering",
            )) {
                for (uri in listOf(sentinel.toUri().toASCIIString(), network)) {
                    val xml = """<!DOCTYPE w:$root [<!ENTITY external SYSTEM "$uri">]><w:$root $namespace><w:p><w:r><w:t>&external;</w:t></w:r></w:p></w:$root>"""
                    val error = assertThrows(DocumentParseException::class.java) {
                        ApiFormatFix.formatContent(
                            context,
                            docxWithEntries(mapOf("word/document.xml" to safeDocument, part to xml)),
                            "docx", "md",
                        )
                    }
                    assertTrue(error.cause is org.xmlpull.v1.XmlPullParserException)
                    assertTrue("LOCAL_SENTINEL_NOT_DOCUMENT_TEXT" !in error.message.orEmpty())
                }
                val externalDtd = """<!DOCTYPE w:$root SYSTEM "$network"><w:$root $namespace/>"""
                val output = ApiFormatFix.formatContent(
                    context,
                    docxWithEntries(mapOf("word/document.xml" to safeDocument, part to externalDtd)),
                    "docx", "md",
                ).toString(Charsets.UTF_8)
                assertEquals(if (root == "document") "" else "Safe\n", output)
            }
            val ignoredStyles = """<!DOCTYPE w:styles SYSTEM "$network"><w:styles $namespace/>"""
            assertEquals(
                "Safe\n",
                ApiFormatFix.formatContent(
                    context,
                    docxWithEntries(mapOf(
                        "word/document.xml" to safeDocument,
                        "word/styles.xml" to ignoredStyles,
                    )),
                    "docx", "md",
                ).toString(Charsets.UTF_8),
            )
        } finally {
            server.close()
            executor.shutdown()
            try {
                responder.get(2, TimeUnit.SECONDS)
            } finally {
                executor.shutdownNow()
                Files.delete(sentinel)
            }
        }
        assertEquals("DOCX parsing must not make HTTP requests", 0, requests.get())
    }

    @Test
    fun docxSplitRunsPreserveUnicodeAndEscapeHtml() {
        val context = RuntimeEnvironment.getApplication()
        val source = docxWithDocumentXml(
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>caf</w:t></w:r><w:r><w:t>é </w:t></w:r><w:r><w:t>&lt;scr</w:t></w:r><w:r><w:t>ipt&gt;alert(1)&lt;/script&gt;</w:t></w:r></w:p></w:body></w:document>""",
        )

        val markdown = ApiFormatFix.formatContent(context, source, "docx", "md")
            .toString(Charsets.UTF_8)
        assertEquals("café \\<script\\>alert\\(1\\)\\<\\/script\\>\n", markdown)

        val html = ApiFormatFix.formatContent(context, source, "docx", "html")
            .toString(Charsets.UTF_8)
        assertTrue("<p>café &lt;script&gt;alert(1)&lt;/script&gt;</p>" in html)
        assertTrue("<script>" !in html)
    }

    @Test
    fun pdfBytesRoundTripThroughTextExtraction() {
        val context = RuntimeEnvironment.getApplication()
        val source = "# Summary\n\n- First item".toByteArray()
        val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf")
        val extracted = PDDocument.load(ByteArrayInputStream(pdf)).use(PDFTextStripper()::getText)
        val markdown = ApiFormatFix.formatContent(context, pdf, "pdf", "md")
            .toString(Charsets.UTF_8)

        assertTrue(String(pdf, 0, 4) == "%PDF")
        assertTrue("Summary" in extracted)
        assertTrue("First item" in extracted)
        assertTrue("Summary" in markdown)
        assertTrue("First item" in markdown)
    }

    @Test
    fun scannedPdfWithoutTextLayerReturnsEmptyText() {
        val context = RuntimeEnvironment.getApplication()
        val scannedPdf = PDDocument().use { document ->
            document.addPage(PDPage())
            ByteArrayOutputStream().also(document::save).toByteArray()
        }

        assertEquals(
            "",
            ApiFormatFix.formatContent(context, scannedPdf, "pdf", "md").toString(Charsets.UTF_8),
        )
    }

    @Test
    fun encryptedPdfsAreRejectedWithFormatContext() {
        val context = RuntimeEnvironment.getApplication()
        fun encryptedPdf(userPassword: String): ByteArray =
            PDDocument().use { document ->
                document.addPage(PDPage())
                val permission = AccessPermission()
                permission.setCanExtractContent(false)
                val policy = StandardProtectionPolicy("owner", userPassword, permission)
                policy.encryptionKeyLength = 128
                document.protect(policy)
                ByteArrayOutputStream().also(document::save).toByteArray()
            }

        val ownerOnly = encryptedPdf("")
        val withUserPassword = encryptedPdf("user")

        val ownerOnlyError = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, ownerOnly, "pdf", "md")
        }
        assertTrue(ownerOnlyError.message!!.contains("encrypted PDFs are not supported"))

        val userPasswordError = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, withUserPassword, "pdf", "md")
        }
        assertTrue(userPasswordError.message!!.contains("Could not read PDF document"))
    }

    @Test
    fun pdfOutputSupportsWinAnsiAndSafelyReplacesUnsupportedUnicode() {
        val context = RuntimeEnvironment.getApplication()
        val hostileText = """<b>literal</b> & <script>alert(1)</script> café"""
        val hostilePdf = ApiFormatFix.formatContent(context, hostileText, "md", "pdf")
        val hostileExtracted = PDDocument.load(ByteArrayInputStream(hostilePdf))
            .use(PDFTextStripper()::getText)
            .trim()
        assertEquals(hostileText, hostileExtracted)

        val supported = ApiFormatFix.formatContent(
            context,
            "café € — “quoted”",
            "md",
            "pdf",
        )
        val extracted = PDDocument.load(ByteArrayInputStream(supported))
            .use(PDFTextStripper()::getText)
            .trim()
        assertEquals("café € — “quoted”", extracted)

        for ((text, expected) in listOf("Привет" to "??????", "😀" to "?")) {
            val unsupported = ApiFormatFix.formatContent(context, text, "md", "pdf")
            val replaced = PDDocument.load(ByteArrayInputStream(unsupported))
                .use(PDFTextStripper()::getText)
                .trim()
            assertEquals(expected, replaced)
        }
    }

    @Test
    fun invalidFormatsAndPresetsFailExplicitly() {
        val context = RuntimeEnvironment.getApplication()
        val malformedUtf8 = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(
                context,
                byteArrayOf(0x61, 0xc3.toByte(), 0x28),
                "md",
                "html",
            )
        }
        assertEquals(
            "Could not decode .MD document as UTF-8 at byte offset 1.",
            malformedUtf8.message,
        )
        assertTrue(malformedUtf8.cause != null)

        try {
            ApiFormatFix.formatContent(context, "text", "docx", "md")
            throw AssertionError("Expected text input for DOCX to fail")
        } catch (error: IllegalArgumentException) {
            assertTrue(error.message!!.contains("String input"))
        }

        try {
            ApiFormatFix.formatText("text", "md", "pdf")
            throw AssertionError("Expected unsupported text output to fail")
        } catch (error: IllegalArgumentException) {
            assertTrue(error.message!!.contains("formatContent"))
        }

        try {
            ApiFormatFix.formatText("text", "md", "html", preset = "unknown")
            throw AssertionError("Expected unknown preset to fail")
        } catch (error: IllegalArgumentException) {
            assertTrue(error.message!!.contains("Unknown preset"))
        }
    }

    @Test
    fun unsupportedExtensionsFailExplicitly() {
        val context = RuntimeEnvironment.getApplication()
        val unsupportedInput = assertThrows(IllegalArgumentException::class.java) {
            ApiFormatFix.formatContent(context, "text".toByteArray(), "xyz", "md")
        }
        assertEquals("Unsupported input format .xyz.", unsupportedInput.message)

        val missingInputExtension = assertThrows(IllegalArgumentException::class.java) {
            ApiFormatFix.formatContent(context, "text".toByteArray(), "", "md")
        }
        assertEquals("Unsupported input format (no extension).", missingInputExtension.message)

        val unsupportedOutput = assertThrows(IllegalArgumentException::class.java) {
            ApiFormatFix.formatContent(context, "text".toByteArray(), "md", "xyz")
        }
        assertEquals("Unsupported output format .xyz.", unsupportedOutput.message)

        val missingOutputExtension = assertThrows(IllegalArgumentException::class.java) {
            ApiFormatFix.formatContent(context, "text".toByteArray(), "md", "")
        }
        assertEquals("Unsupported output format (no extension).", missingOutputExtension.message)
        assertTrue(unsupportedInput is IllegalArgumentException)
    }

    @Test
    fun truncatedDocxArchiveFailsWithFormatContext() {
        val context = RuntimeEnvironment.getApplication()
        val source = docxWithDocumentXml(
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Document text</w:t></w:r></w:p></w:body></w:document>""",
        )
        val truncated = source.copyOf(source.size - 22)

        val error = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, truncated, "docx", "md")
        }

        assertTrue(error.message!!.contains("Could not read DOCX document"))
    }

    @Test
    fun resourceLimitsRejectOversizedTextAndInputs() {
        val context = RuntimeEnvironment.getApplication()
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                "A longer document".toByteArray(),
                "md",
                "html",
                resourceLimits = ResourceLimits(maxInputBytes = 4),
            )
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatText(
                "A longer document",
                "md",
                "html",
                resourceLimits = ResourceLimits(maxTextChars = 4),
            )
        }
        assertThrows(IllegalArgumentException::class.java) {
            ResourceLimits(maxTextChars = 0)
        }
        assertThrows(IllegalArgumentException::class.java) {
            ResourceLimits(maxTotalDecompressedBytes = 0)
        }
    }

    @Test
    fun inputByteLimitsCountUtf8BytesAndAreUnlimitedByDefault() {
        val context = RuntimeEnvironment.getApplication()
        val text = "é"
        val bytes = text.toByteArray(Charsets.UTF_8)

        assertEquals(
            "é\n",
            ApiFormatFix.formatContent(
                context,
                bytes,
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 2),
            ).toString(Charsets.UTF_8),
        )
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                bytes,
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 1),
            )
        }

        assertEquals(
            "é\n",
            ApiFormatFix.formatText(
                text,
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 2),
            ),
        )
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatText(
                text,
                "md",
                "md",
                resourceLimits = ResourceLimits(maxInputBytes = 1),
            )
        }

        val largeText = "é".repeat(32_768)
        assertEquals("$largeText\n", ApiFormatFix.formatText(largeText, "md", "md"))
    }

    @Test
    fun resourceLimitsRejectPdfPageCountAndExtractedText() {
        val context = RuntimeEnvironment.getApplication()
        val onePage = ApiFormatFix.formatContent(
            context,
            "Single page",
            "md",
            "pdf",
        )
        ApiFormatFix.formatContent(
            context,
            onePage,
            "pdf",
            "md",
            resourceLimits = ResourceLimits(maxPdfPages = 1),
        )

        val source = PDDocument().use { document ->
            document.addPage(PDPage())
            document.addPage(PDPage())
            ByteArrayOutputStream().also { document.save(it) }.toByteArray()
        }

        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                source,
                "pdf",
                "md",
                resourceLimits = ResourceLimits(maxPdfPages = 1),
            )
        }

        assertEquals(
            "😀\n",
            ApiFormatFix.formatText(
                "😀",
                "md",
                "md",
                resourceLimits = ResourceLimits(maxTextChars = 1),
            ),
        )
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatText(
                "😀x",
                "md",
                "md",
                resourceLimits = ResourceLimits(maxTextChars = 1),
            )
        }

        val textPdf = ApiFormatFix.formatContent(
            context,
            "Cat",
            "md",
            "pdf",
        )
        val exactTextLimit = PDDocument.load(ByteArrayInputStream(textPdf)).use { pdf ->
            val extracted = PDFTextStripper().getText(pdf)
            extracted.codePointCount(0, extracted.length)
        }
        assertTrue(
            "Cat" in ApiFormatFix.formatContent(
                context,
                textPdf,
                "pdf",
                "md",
                resourceLimits = ResourceLimits(maxTextChars = exactTextLimit),
            ).toString(Charsets.UTF_8),
        )
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                textPdf,
                "pdf",
                "md",
                resourceLimits = ResourceLimits(maxTextChars = exactTextLimit - 1),
            )
        }
    }

    @Test
    fun decompressedDocxLimitAndMalformedDocumentsHaveFormatDiagnostics() {
        val context = RuntimeEnvironment.getApplication()
        val validXml =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Document text</w:t></w:r></w:p></w:body></w:document>"""
        val docx = docxWithDocumentXml(validXml)

        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                docx,
                "docx",
                "md",
                resourceLimits = ResourceLimits(maxDecompressedBytes = 32),
            )
        }

        val limit = 256L
        val numberingXml =
            """<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><!--${"n".repeat(100)}--></w:numbering>"""
        val stylesXml =
            """<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><!--${"s".repeat(220)}--></w:styles>"""
        val documentSize = validXml.toByteArray(Charsets.UTF_8).size
        val numberingSize = numberingXml.toByteArray(Charsets.UTF_8).size
        val stylesSize = stylesXml.toByteArray(Charsets.UTF_8).size
        assertTrue(documentSize <= limit)
        assertTrue(numberingSize <= limit)
        assertTrue(stylesSize > limit)
        assertTrue(documentSize + numberingSize > limit)
        val scopedDocx = docxWithEntries(
            mapOf(
                "word/document.xml" to validXml,
                "word/numbering.xml" to numberingXml,
                "word/styles.xml" to stylesXml,
            ),
        )
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                scopedDocx,
                "docx",
                "md",
                resourceLimits = ResourceLimits(maxDecompressedBytes = limit),
            )
        }

        val oversizedNumbering =
            """<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><!--${"n".repeat(220)}--></w:numbering>"""
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                docxWithDocumentXml(validXml, oversizedNumbering),
                "docx",
                "md",
                resourceLimits = ResourceLimits(maxDecompressedBytes = limit),
            )
        }
    }

    @Test
    fun docxStylesAndNumberingIndependentlyHonorPerPartByteBoundary() {
        val context = RuntimeEnvironment.getApplication()
        val documentXml =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>text</w:t></w:r></w:p></w:body></w:document>"""
        val namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        val parts = mapOf(
            "word/styles.xml" to
                """<w:styles xmlns:w="$namespace"><!--${"s".repeat(300)}--></w:styles>""",
            "word/numbering.xml" to
                """<w:numbering xmlns:w="$namespace"><!--${"n".repeat(300)}--></w:numbering>""",
        )
        for ((name, xml) in parts) {
            val size = xml.toByteArray(Charsets.UTF_8).size
            assertTrue(documentXml.toByteArray(Charsets.UTF_8).size < size)
            val docx = docxWithEntries(mapOf("word/document.xml" to documentXml, name to xml))
            for (limit in listOf(size + 1, size)) {
                assertTrue(
                    "text" in ApiFormatFix.formatContent(
                        context, docx, "docx", "md",
                        resourceLimits = ResourceLimits(maxDecompressedBytes = limit.toLong()),
                    ).toString(Charsets.UTF_8),
                )
            }
            val error = assertThrows(ResourceLimitException::class.java) {
                ApiFormatFix.formatContent(
                    context, docx, "docx", "md",
                    resourceLimits = ResourceLimits(maxDecompressedBytes = (size - 1).toLong()),
                )
            }
            assertTrue(error.message!!.contains("maxDecompressedBytes"))
        }
    }

        @Test
        fun zipCompressionRatioAndXmlDepthUseTheSharedHostileFixture() {
            val context = RuntimeEnvironment.getApplication()
            val corpus = hostileInputs()
            val payload = "A".repeat(corpus.getInt("compressionPayloadRepeat"))
            val bomb = docxWithEntries(
                mapOf(
                    "word/document.xml" to
                        """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>""",
                    "custom/payload.bin" to payload,
                ),
            )
            val zipStarted = System.nanoTime()
            val zipError = assertThrows(ResourceLimitException::class.java) {
                ApiFormatFix.formatContent(context, bomb, "docx", "md")
            }
            val zipElapsedMillis = (System.nanoTime() - zipStarted) / 1_000_000
            assertTrue(
                zipError.message!!.contains(
                    "maximum ZIP compression ratio (${corpus.getInt("maxZipCompressionRatio")}:1)",
                ),
            )
            assertTrue("ZIP ratio check took $zipElapsedMillis ms", zipElapsedMillis < 1000)

            val innerDepth = corpus.getInt("xmlNestingDepth")
            val nested = "<w:customXml>".repeat(innerDepth) +
                "<w:t>text</w:t>" +
                "</w:customXml>".repeat(innerDepth)
            val xml =
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>$nested</w:body></w:document>"""
            val started = System.nanoTime()
            val depthError = assertThrows(DocumentParseException::class.java) {
                ApiFormatFix.formatContent(
                    context,
                    docxWithDocumentXml(xml),
                    "docx",
                    "md",
                )
            }
            val elapsedMillis = (System.nanoTime() - started) / 1_000_000
            assertTrue(depthError.message!!.contains("nesting is deeper than 256 levels"))
            assertTrue("deep XML check took $elapsedMillis ms", elapsedMillis < 1000)
        }

    @Test
    fun docxParsedXmlPartsHonorNestingBoundaries() {
        val context = RuntimeEnvironment.getApplication()
        val limit = hostileInputs().getInt("maxXmlNestingDepth")
        val namespace = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        fun packageWithDepth(part: String, depth: Int): ByteArray {
            val text = "<w:p><w:r><w:t>text</w:t></w:r></w:p>"
            val plain = """<w:document xmlns:w="$namespace"><w:body>$text</w:body></w:document>"""
            val nested = "<w:x>".repeat(depth - if (part == "word/document.xml") 5 else 1)
            val closing = "</w:x>".repeat(depth - if (part == "word/document.xml") 5 else 1)
            return if (part == "word/document.xml") {
                docxWithDocumentXml(
                    """<w:document xmlns:w="$namespace"><w:body>$nested$text$closing</w:body></w:document>""",
                )
            } else {
                docxWithDocumentXml(
                    plain,
                    """<w:numbering xmlns:w="$namespace">$nested$closing</w:numbering>""",
                )
            }
        }

        for (part in listOf("word/document.xml", "word/numbering.xml")) {
            for (depth in listOf(limit - 1, limit)) {
                val output = ApiFormatFix.formatContent(
                    context, packageWithDepth(part, depth), "docx", "md",
                ).toString(Charsets.UTF_8)
                assertEquals("text\n", output)
            }
            val error = assertThrows(DocumentParseException::class.java) {
                ApiFormatFix.formatContent(context, packageWithDepth(part, limit + 1), "docx", "md")
            }
            assertTrue(error.message!!.contains("deeper than $limit levels"))
        }
    }

    @Test
    fun zipCompressionRatioHonorsExactBoundary() {
        val context = RuntimeEnvironment.getApplication()
        val corpus = hostileInputs()
        val size = corpus.getInt("zipRatioBoundaryPayloadSize")
        val compressedSize = corpus.getInt("zipRatioBoundaryCompressedBytes")
        assertEquals(corpus.getInt("maxZipCompressionRatio") * compressedSize, size)
        val document =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>text</w:t></w:r></w:p></w:body></w:document>"""
        for (payloadSize in listOf(size - 1, size, size + 1)) {
            val archive = docxWithEntries(
                mapOf("word/document.xml" to document, "custom/payload.bin" to "A".repeat(payloadSize)),
            )
            ZipInputStream(ByteArrayInputStream(archive)).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    zip.readBytes()
                    if (entry.name == "custom/payload.bin") {
                        assertEquals(compressedSize.toLong(), entry.compressedSize)
                    }
                }
            }
            if (payloadSize <= size) {
                assertEquals(
                    "text\n",
                    ApiFormatFix.formatContent(context, archive, "docx", "md").toString(Charsets.UTF_8),
                )
            } else {
                assertThrows(ResourceLimitException::class.java) {
                    ApiFormatFix.formatContent(context, archive, "docx", "md")
                }
            }
        }
    }

        @Test
        fun decompressedStylesXmlHonorsMaxDecompressedBytes() {
            val context = RuntimeEnvironment.getApplication()
            val documentXml =
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Document text</w:t></w:r></w:p></w:body></w:document>"""
            val stylesXml =
                """<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><!--${"s".repeat(220)}--></w:styles>"""
            val stylesBytes = stylesXml.toByteArray(Charsets.UTF_8).size
            val input = docxWithEntries(
                mapOf(
                    "word/document.xml" to documentXml,
                    "word/styles.xml" to stylesXml,
                ),
            )

            assertThrows(ResourceLimitException::class.java) {
                ApiFormatFix.formatContent(
                    context,
                    input,
                    "docx",
                    "md",
                    resourceLimits = ResourceLimits(maxDecompressedBytes = stylesBytes.toLong() - 1),
                )
            }
        }

    @Test
    fun malformedDocumentsHaveFormatDiagnostics() {
        val context = RuntimeEnvironment.getApplication()
        val docxError = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(
                context,
                docxWithDocumentXml("<broken"),
                "docx",
                "md",
            )
        }
        assertTrue(docxError.message!!.contains("Could not read DOCX document"))
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, "not a zip".toByteArray(), "docx", "md")
        }

        val pdfError = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, "not a PDF".toByteArray(), "pdf", "md")
        }
        assertTrue(pdfError.message!!.contains("Could not read PDF document"))

        val truncatedPdfError = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, "%PDF-1.7\n".toByteArray(), "pdf", "md")
        }
        assertTrue(truncatedPdfError.message!!.contains("Could not read PDF document"))
    }

    @Test
    fun malformedDocxDiagnosticsDoNotEchoXmlContent() {
        val context = RuntimeEnvironment.getApplication()
        val sentinel = "PRIVATE_DOCUMENT_SENTINEL"
        val malformed = "<$sentinel></different>"
        val validDocument = """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>"""

        for (part in listOf("word/document.xml", "word/numbering.xml")) {
            val input = docxWithEntries(
                mapOf("word/document.xml" to validDocument, part to malformed),
            )
            val error = assertThrows(DocumentParseException::class.java) {
                ApiFormatFix.formatContent(context, input, "docx", "md")
            }
            assertTrue(error.message!!.contains("DOCX"))
            assertTrue(sentinel !in error.message.orEmpty())
            assertTrue(error.cause is org.xmlpull.v1.XmlPullParserException)
        }
    }

    @Test
    fun malformedAndTruncatedDocxXmlDocumentsCurrentBehavior() {
        val context = RuntimeEnvironment.getApplication()
        val document =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>text</w:t></w:r></w:p></w:body></w:document>"""
        for (part in listOf("word/document.xml", "word/numbering.xml")) {
            val entries = mutableMapOf("word/document.xml" to document)
            entries[part] = "<broken"
            val error = assertThrows(DocumentParseException::class.java) {
                ApiFormatFix.formatContent(context, docxWithEntries(entries), "docx", "md")
            }
            assertTrue(error.message!!.contains("Could not read DOCX document"))

            entries[part] = "<root><child>"
            val expected = if (part == "word/document.xml") "" else "text\n"
            assertEquals(
                expected,
                ApiFormatFix.formatContent(context, docxWithEntries(entries), "docx", "md")
                    .toString(Charsets.UTF_8),
            )
        }
        for (broken in listOf("<broken", "<root><child>")) {
            val ignoredStyles = docxWithEntries(
                mapOf("word/document.xml" to document, "word/styles.xml" to broken),
            )
            assertEquals(
                "text\n",
                ApiFormatFix.formatContent(context, ignoredStyles, "docx", "md").toString(Charsets.UTF_8),
            )
        }
    }

    @Test
    fun duplicateDocxDocumentEntriesCurrentlyUseLastEntry() {
        fun document(text: String): String =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>$text</w:t></w:r></w:p></w:body></w:document>"""

        val archive = docxWithEntries(
            linkedMapOf(
                "word/document.xm2" to document("first"),
                "word/document.xml" to document("second"),
            ),
        )
        val alias = "word/document.xm2".toByteArray(Charsets.UTF_8)
        val name = "word/document.xml".toByteArray(Charsets.UTF_8)
        var replacements = 0
        for (offset in 0..archive.size - alias.size) {
            if (alias.indices.all { archive[offset + it] == alias[it] }) {
                name.copyInto(archive, offset)
                replacements++
            }
        }
        assertEquals(2, replacements)
        val output = ApiFormatFix.formatContent(
            RuntimeEnvironment.getApplication(), archive, "docx", "md",
        ).toString(Charsets.UTF_8)
        assertEquals("second\n", output)
    }

    @Test
    fun malformedZipDirectoryMetadataDocumentsCurrentBehavior() {
        val context = RuntimeEnvironment.getApplication()
        val document =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>text</w:t></w:r></w:p></w:body></w:document>"""
        val source = docxWithDocumentXml(document)
        val end = source.size - 22
        fun uint32(bytes: ByteArray, offset: Int): Int =
            (0..3).fold(0) { value, index ->
                value or ((bytes[offset + index].toInt() and 0xff) shl (8 * index))
            }
        val directory = end - uint32(source, end + 12)

        val count = source.copyOf()
        count[end + 8] = 0
        count[end + 9] = 0
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, count, "docx", "md")
        }

        val signature = source.copyOf()
        repeat(4) { signature[directory + it] = 0 }
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, signature, "docx", "md")
        }

        val offset = source.copyOf()
        repeat(4) { index -> offset[end + 16 + index] = ((directory + 1) ushr (8 * index)).toByte() }
        assertEquals(
            "text\n",
            ApiFormatFix.formatContent(context, offset, "docx", "md").toString(Charsets.UTF_8),
        )
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, source.copyOf(end), "docx", "md")
        }

        fun uint16(bytes: ByteArray, offset: Int): Int =
            (bytes[offset].toInt() and 0xff) or ((bytes[offset + 1].toInt() and 0xff) shl 8)
        val dataStart = 30 + uint16(source, 26) + uint16(source, 28)
        val removed = dataStart + uint32(source, directory + 20) - 1
        val truncated = ByteArray(source.size - 1)
        source.copyInto(truncated, endIndex = removed)
        source.copyInto(truncated, destinationOffset = removed, startIndex = removed + 1)
        repeat(4) { index ->
            truncated[end - 1 + 16 + index] = ((directory - 1) ushr (8 * index)).toByte()
        }
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, truncated, "docx", "md")
        }
    }

    @Test
    fun totalDecompressedDocxLimitCountsEveryZipEntry() {
        val context = RuntimeEnvironment.getApplication()
        val documentXml =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Document text</w:t></w:r></w:p></w:body></w:document>"""
        val attachment = "a".repeat(1024)
        val documentBytes = documentXml.toByteArray(Charsets.UTF_8).size
        val totalBytes = documentBytes + attachment.toByteArray(Charsets.UTF_8).size
        val docx = docxWithEntries(
            mapOf(
                "word/document.xml" to documentXml,
                "custom/attachment.bin" to attachment,
            ),
        )

        for (limit in listOf(totalBytes + 1, totalBytes)) {
            assertTrue(
                "Document text" in ApiFormatFix.formatContent(
                    context,
                    docx,
                    "docx",
                    "md",
                    resourceLimits = ResourceLimits(maxTotalDecompressedBytes = limit.toLong()),
                ).toString(Charsets.UTF_8),
            )
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                docx,
                "docx",
                "md",
                resourceLimits =
                    ResourceLimits(maxTotalDecompressedBytes = totalBytes.toLong() - 1),
            )
        }
    }

    @Test
    fun docxZipEntryCountAndCentralDirectoryLimitsApply() {
        val context = RuntimeEnvironment.getApplication()
        val documentXml =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>bounded</w:t></w:r></w:p></w:body></w:document>"""

        fun entriesWithCount(count: Int): Map<String, String> =
            buildMap {
                put("word/document.xml", documentXml)
                repeat(count - 1) { index -> put("custom/$index.bin", "") }
            }

        for (count in listOf(9_999, 10_000)) {
            assertTrue(
                "bounded" in ApiFormatFix.formatContent(
                    context,
                    docxWithEntries(entriesWithCount(count)),
                    "docx",
                    "md",
                ).toString(Charsets.UTF_8),
            )
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(
                context,
                docxWithEntries(entriesWithCount(10_001)),
                "docx",
                "md",
            )
        }

        val oversizedDirectory = docxWithDocumentXml(documentXml)
        val endRecord = (oversizedDirectory.size - 22 downTo 0).firstOrNull { offset ->
            (oversizedDirectory[offset].toInt() and 0xff) == 0x50 &&
                (oversizedDirectory[offset + 1].toInt() and 0xff) == 0x4b &&
                (oversizedDirectory[offset + 2].toInt() and 0xff) == 0x05 &&
                (oversizedDirectory[offset + 3].toInt() and 0xff) == 0x06
        } ?: throw AssertionError("ZIP end record not found")
        val declaredSize = 16 * 1024 * 1024 + 1
        repeat(4) { index ->
            oversizedDirectory[endRecord + 12 + index] =
                (declaredSize ushr (8 * index)).toByte()
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatContent(context, oversizedDirectory, "docx", "md")
        }
    }

    @Test
    fun docxCentralDirectorySizeHonorsExactBoundary() {
        val context = RuntimeEnvironment.getApplication()
        val limit = 16 * 1024 * 1024
        val document =
            """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>bounded</w:t></w:r></w:p></w:body></w:document>"""
        for (size in listOf(limit - 1, limit, limit + 1)) {
            val output = ByteArrayOutputStream()
            ZipOutputStream(output).use { zip ->
                val documentName = "word/document.xml"
                zip.putNextEntry(ZipEntry(documentName))
                zip.write(document.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
                var remaining = size - 46 - documentName.length
                var index = 0
                while (remaining > 0) {
                    val name = "custom/${index.toString().padStart(4, '0')}.bin"
                    val recordSize = minOf(65_536, remaining)
                    assertTrue(recordSize >= 46 + name.length)
                    val entry = ZipEntry(name)
                    entry.comment = "x".repeat(recordSize - 46 - name.length)
                    zip.putNextEntry(entry)
                    zip.closeEntry()
                    remaining -= recordSize
                    index++
                }
            }
            val bytes = output.toByteArray()
            val offset = bytes.size - 10
            val directorySize = (0..3).fold(0) { value, index ->
                value or ((bytes[offset + index].toInt() and 0xff) shl (8 * index))
            }
            assertEquals(size, directorySize)
            if (size <= limit) {
                assertEquals(
                    "bounded\n",
                    ApiFormatFix.formatContent(context, bytes, "docx", "md").toString(Charsets.UTF_8),
                )
            } else {
                assertThrows(ResourceLimitException::class.java) {
                    ApiFormatFix.formatContent(context, bytes, "docx", "md")
                }
            }
        }
    }

    @Test
    fun hiddenCharacterInspectionAndCleanupAreOptIn() {
        val context = RuntimeEnvironment.getApplication()
        val source = "safe\u2066secret\u2069\u00a0👩\u200d💻"

        val findings = ApiFormatFix.inspectText(source, "md")
        assertEquals(listOf("U+2066", "U+2069", "U+00A0"), findings.map { it.codepoint })
        assertEquals(source, ApiFormatFix.formatText(source, "md", "md").trimEnd())

        val cleaned = ApiFormatFix.formatContent(
            context,
            source,
            "md",
            "md",
            removeHiddenCharacters = true,
        ).toString(Charsets.UTF_8)
        assertEquals("safesecret 👩\u200d💻\n", cleaned)
        assertTrue(ApiFormatFix.inspectContent(context, source, "md").isNotEmpty())
    }

    @Test
    fun customTemplateAndColorsAreSupportedAndValidated() {
        val template = FormatTemplate("custom", "Georgia", 12f, 18f, "custom")
        val colors = FormatColorScheme("custom", "#111111", "#222222", "#333333")
        val html = ApiFormatFix.formatText(
            "A document.",
            "txt",
            "html",
            template,
            colors,
        )

        assertTrue("Georgia" in html)
        assertTrue("#222222" in html)

        try {
            ApiFormatFix.formatText(
                "A document.",
                "txt",
                "html",
                template,
                colors.copy(heading = "</style><script>"),
            )
            throw AssertionError("Expected unsafe custom colors to fail")
        } catch (error: IllegalArgumentException) {
            assertTrue(error.message!!.contains("six-digit hexadecimal"))
        }
    }

    private fun docxWithDocumentXml(xml: String, numberingXml: String? = null): ByteArray =
        docxWithEntries(
            buildMap {
                put("word/document.xml", xml)
                numberingXml?.let { put("word/numbering.xml", it) }
            },
        )

    private fun hostileInputs(): JSONObject {
        val stream = requireNotNull(javaClass.getResourceAsStream("/hostile-inputs.json"))
        return JSONObject(stream.bufferedReader(Charsets.UTF_8).use { it.readText() })
    }

    private fun docxWithEntries(entries: Map<String, String>): ByteArray =
        ByteArrayOutputStream().also { output ->
            ZipOutputStream(output).use { zip ->
                entries.forEach { (name, value) ->
                    zip.putNextEntry(ZipEntry(name))
                    zip.write(value.toByteArray(Charsets.UTF_8))
                    zip.closeEntry()
                }
            }
        }.toByteArray()
}
