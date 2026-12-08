package com.niktifin47.apiformatfix

import org.json.JSONObject
import org.junit.Assert.assertEquals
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

    private fun contract(): JSONObject {
        val stream = requireNotNull(javaClass.getResourceAsStream("/cross-platform-contract.json"))
        return JSONObject(stream.bufferedReader(Charsets.UTF_8).use { it.readText() })
    }
}
