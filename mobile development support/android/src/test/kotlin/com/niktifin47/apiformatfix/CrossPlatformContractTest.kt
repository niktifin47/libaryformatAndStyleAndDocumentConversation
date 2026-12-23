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
        val output = ByteArrayOutputStream()
        ZipOutputStream(output).use { zip ->
            for (name in entries.keys()) {
                val value = entries.get(name)
                val xml = if (value is JSONArray) value.strings().joinToString("\n") else entries.getString(name)
                zip.putNextEntry(ZipEntry(name))
                zip.write(xml.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
        }
        val source = output.toByteArray()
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
        val source = fixture.getJSONArray("pdfLines").strings().joinToString("\n").toByteArray(Charsets.US_ASCII)
        val markdown = ApiFormatFix.formatContent(context, source, ".pdf", ".md").toString(Charsets.UTF_8)
        assertEquals(fixture.getJSONArray("pdfWords").strings(), markdown.trim().split(Regex("\\s+")))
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
    fun sharedDocxPreservesTextTabsAndBreaksOnly() {
        val fixture = contract().getJSONObject("docxWhitespace")
        val xml = readResource(fixture.getString("xml"))
        val archive = ByteArrayOutputStream()
        ZipOutputStream(archive).use { zip ->
            zip.putNextEntry(ZipEntry("word/document.xml"))
            zip.write(xml.toByteArray(Charsets.UTF_8))
            zip.closeEntry()
        }
        val context = RuntimeEnvironment.getApplication()
        val actual = ApiFormatFix.formatContent(context, archive.toByteArray(), ".docx", ".md").toString(Charsets.UTF_8)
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

    private fun JSONArray.strings(): List<String> = List(length(), ::getString)

    private fun contract(): JSONObject = readFixture("cross-platform-contract.json")

    private fun readFixture(name: String): JSONObject = JSONObject(readResource(name))

    private fun readResource(name: String): String {
        val stream = requireNotNull(javaClass.getResourceAsStream("/$name"))
        return stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
    }
}
