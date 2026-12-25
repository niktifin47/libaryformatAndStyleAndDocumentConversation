package com.niktifin47.apiformatfix

import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class CrossPlatformContractTest {
    @Test
    fun docxExtractionFidelityMatchesTheSharedFixture() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = readFixture("extraction-fidelity.json")
        val entries = fixture.getJSONObject("docxEntries")
        val source = docx(entries.keys().asSequence().associateWith { name ->
            val value = entries.get(name)
            if (value is JSONArray) value.lines().joinToString("\n") else entries.getString(name)
        })
        val actual = ApiFormatFix.formatContent(context, source, ".docx", ".md").toString(Charsets.UTF_8)
        assertEquals(fixture.getJSONObject("docxMarkdown").getString("npmAndAndroid"), actual)

        val html = ApiFormatFix.formatContent(context, source, ".docx", ".html").toString(Charsets.UTF_8)
        assertTrue(html.contains("<p>Visible link label</p>"))
        assertFalse(html.contains("https://example.invalid/destination"))
    }

    @Test
    fun pdfExtractionFollowsStreamOrderForTheSharedTwoColumnSample() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = readFixture("extraction-fidelity.json")
        val source = fixture.getJSONArray("pdfLines").lines().joinToString("\n").toByteArray(Charsets.US_ASCII)
        val markdown = ApiFormatFix.formatContent(context, source, ".pdf", ".md").toString(Charsets.UTF_8)
        assertEquals(fixture.getJSONArray("pdfWords").lines(), markdown.trim().split(Regex("\\s+")))
    }

    @Test
    fun sharedConversionFixturesMatchExpectedMarkdown() {
        val context = RuntimeEnvironment.getApplication()
        val conversions = contract().getJSONArray("conversions")

        for (index in 0 until conversions.length()) {
            val fixture = conversions.getJSONObject(index)
            val actual = ApiFormatFix.formatContent(
                context,
                fixture.getString("input"),
                fixture.getString("inputFormat"),
                fixture.getString("outputFormat"),
            ).toString(Charsets.UTF_8)

            assertEquals(fixture.getString("name"), fixture.getString("expected"), actual)
            val decoded = ApiFormatFix.formatContent(
                context,
                fixture.getString("input").toByteArray(Charsets.UTF_8),
                fixture.getString("inputFormat"),
                fixture.getString("outputFormat"),
            ).toString(Charsets.UTF_8)
            assertEquals(fixture.getString("name"), fixture.getString("expected"), decoded)
        }
    }

    @Test
    fun sharedDocxPreservesTextTabsAndBreaksOnly() {
        val fixture = contract().getJSONObject("docxWhitespace")
        val source = docx(mapOf("word/document.xml" to readResource(fixture.getString("xml"))))
        val context = RuntimeEnvironment.getApplication()
        val actual = ApiFormatFix.formatContent(context, source, ".docx", ".md").toString(Charsets.UTF_8)
        assertEquals(fixture.getString("expected"), actual)
    }

    @Test
    fun sharedMalformedInputsReportParseErrors() {
        val context = RuntimeEnvironment.getApplication()
        val fixtures = contract().getJSONArray("malformedInputs")
        for (index in 0 until fixtures.length()) {
            val fixture = fixtures.getJSONObject(index)
            val bytes = fixture.getJSONArray("bytes")
            val error = assertThrows(fixture.getString("name"), DocumentParseException::class.java) {
                ApiFormatFix.formatContent(
                    context,
                    ByteArray(bytes.length()) { bytes.getInt(it).toByte() },
                    fixture.getString("inputFormat"),
                    ".md",
                )
            }
            assertTrue(error.message, error.message.orEmpty().startsWith(fixture.getString("diagnosticPrefix")))
        }
    }

    @Test
    fun sharedHiddenCharactersAreReportedAndOnlyRemovedOnRequest() {
        val context = RuntimeEnvironment.getApplication()
        val fixture = contract().getJSONObject("hiddenCharacters")
        val expected = fixture.getJSONArray("findings")
        val input = fixture.getString("input")
        val findings = ApiFormatFix.inspectText(input, ".md")
        assertEquals(expected.length(), findings.size)
        for ((index, finding) in findings.withIndex()) {
            val item = expected.getJSONObject(index)
            assertEquals(item.getInt("blockIndex"), finding.blockIndex)
            assertEquals(item.getInt("offset"), finding.offset)
            assertEquals(item.getString("codepoint"), finding.codepoint)
        }
        val preserved = ApiFormatFix.formatContent(context, input, ".md", ".md")
        assertEquals(input + "\n", preserved.toString(Charsets.UTF_8))
        val cleaned = ApiFormatFix.formatContent(context, input, ".md", ".md", removeHiddenCharacters = true)
        assertEquals(fixture.getString("cleaned"), cleaned.toString(Charsets.UTF_8))
    }

    @Test
    fun sharedCapabilitiesMatchAndUnsupportedInputsAreExplicitlyExcluded() {
        val data = contract()
        val capabilities = ApiFormatFix.getFormatCapabilities()
        val expected = data.getJSONArray("sharedCapabilities")

        for (index in 0 until expected.length()) {
            val format = expected.getJSONObject(index)
            val actual = requireNotNull(capabilities[format.getString("extension")])
            assertEquals(format.getBoolean("canRead"), actual.canRead)
            assertEquals(format.getBoolean("canWrite"), actual.canWrite)
        }

        val excludedInputs = data.getJSONArray("androidExcludedInputs")
        for (index in 0 until excludedInputs.length()) {
            val extension = excludedInputs.getString(index)
            assertTrue(capabilities[extension]?.canRead != true)
        }
    }

    @Test
    fun unsupportedFormatsAndInvalidOptionsUseTypedCompatibleExceptions() {
        val context = RuntimeEnvironment.getApplication()
        val unsupported = assertThrows(UnsupportedFormatException::class.java) {
            ApiFormatFix.formatContent(context, byteArrayOf(), ".rtf", ".md")
        }
        assertTrue(unsupported is IllegalArgumentException)

        val invalidOption = assertThrows(InvalidOptionException::class.java) {
            ApiFormatFix.formatText("text", ".md", ".html", preset = "unlisted")
        }
        assertTrue(invalidOption is IllegalArgumentException)
    }

    @Test
    fun resourceLimitFieldsRejectInvalidValuesWithAlignedMessages() {
        val limits = contract().getJSONArray("resourceLimits")

        for (index in 0 until limits.length()) {
            val name = limits.getJSONObject(index).getString("nodeName")
            val error = assertThrows(InvalidOptionException::class.java) {
                when (name) {
                    "maxInputBytes" -> ResourceLimits(maxInputBytes = 0)
                    "maxPdfPages" -> ResourceLimits(maxPdfPages = 0)
                    "maxTextChars" -> ResourceLimits(maxTextChars = 0)
                    "maxDecompressedBytes" -> ResourceLimits(maxDecompressedBytes = 0)
                    "maxTotalDecompressedBytes" -> ResourceLimits(maxTotalDecompressedBytes = 0)
                    else -> throw AssertionError("Unknown resource limit: $name")
                }
            }

            assertEquals("$name must be a positive integer when set.", error.message)
        }
    }

    private fun JSONArray.lines(): List<String> = List(length(), ::getString)

    private fun contract(): JSONObject = readFixture("cross-platform-contract.json")

    private fun readFixture(name: String): JSONObject = JSONObject(readResource(name))

    private fun readResource(name: String): String {
        val stream = requireNotNull(javaClass.getResourceAsStream("/$name"))
        return stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
    }

    private fun docx(entries: Map<String, String>): ByteArray {
        val output = ByteArrayOutputStream()
        ZipOutputStream(output).use { zip ->
            for ((name, xml) in entries) {
                zip.putNextEntry(ZipEntry(name))
                zip.write(xml.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
        }
        return output.toByteArray()
    }
}
