package com.niktifin47.apiformatfix

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AtomicFileConversionInstrumentedTest {
    @Test
    fun docxValidationUsesAndroidZipAndXmlParsers() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val valid = ApiFormatFix.formatContent(context, "Title", "txt", "docx")
        assertEquals(
            "Title\n",
            ApiFormatFix.formatContent(context, valid, "docx", "md").toString(Charsets.UTF_8),
        )
        val invalidOffset = valid.copyOf()
        val end = invalidOffset.size - 22
        invalidOffset[end + 16] = (invalidOffset[end + 16].toInt() xor 1).toByte()
        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, invalidOffset, "docx", "md")
        }

        val brokenXml = ByteArrayOutputStream().also { output ->
            ZipOutputStream(output).use { zip ->
                zip.putNextEntry(ZipEntry("word/document.xml"))
                zip.write("<root><child>".toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
        }.toByteArray()
        val error = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatContent(context, brokenXml, "docx", "md")
        }
        assertTrue(error.cause is org.xmlpull.v1.XmlPullParserException)
    }

    @Test
    fun conversionReplacesFileAndFailuresPreserveIt() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(context.cacheDir, "atomic-test-${UUID.randomUUID()}")
        assertTrue(directory.mkdir())
        val input = File(directory, "input.md")
        val output = File(directory, "output.md")
        val malformed = File(directory, "malformed.docx")
        try {
            input.writeText("# Title")
            output.writeText("previous")
            ApiFormatFix.formatFile(context, input, output)
            assertEquals("# Title\n", output.readText())

            malformed.writeText("invalid archive")
            assertThrows(DocumentParseException::class.java) {
                ApiFormatFix.formatFile(context, malformed, output)
            }
            assertEquals("# Title\n", output.readText())

            val missing = File(directory, "missing/output.md")
            assertThrows(IOException::class.java) {
                ApiFormatFix.formatFile(context, input, missing)
            }
            assertFalse(missing.exists())
            assertEquals(setOf("input.md", "output.md", "malformed.docx"), directory.list()!!.toSet())
        } finally {
            if (input.exists()) assertTrue(input.delete())
            if (output.exists()) assertTrue(output.delete())
            if (malformed.exists()) assertTrue(malformed.delete())
            assertTrue(directory.delete())
        }
    }

    @Test
    fun unwritableDirectoryDoesNotDamageDestination() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(context.cacheDir, "atomic-test-${UUID.randomUUID()}")
        assertTrue(directory.mkdir())
        val input = File(directory, "input.md")
        val outputDirectory = File(directory, "protected")
        val output = File(outputDirectory, "output.md")
        try {
            assertTrue(outputDirectory.mkdir())
            input.writeText("source")
            output.writeText("previous")
            assertTrue(outputDirectory.setWritable(false, false))
            assertThrows(IOException::class.java) {
                ApiFormatFix.formatFile(context, input, output)
            }
            assertEquals("previous", output.readText())
            assertEquals(setOf("output.md"), outputDirectory.list()!!.toSet())
        } finally {
            if (outputDirectory.exists()) assertTrue(outputDirectory.setWritable(true, true))
            if (input.exists()) assertTrue(input.delete())
            if (output.exists()) assertTrue(output.delete())
            if (outputDirectory.exists()) assertTrue(outputDirectory.delete())
            assertTrue(directory.delete())
        }
    }
}
