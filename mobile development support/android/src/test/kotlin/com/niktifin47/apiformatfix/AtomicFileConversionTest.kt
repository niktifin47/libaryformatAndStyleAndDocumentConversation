package com.niktifin47.apiformatfix

import android.system.ErrnoException
import android.system.Os
import java.io.FilterOutputStream
import java.io.IOException
import java.nio.file.Files
import java.nio.file.Paths
import java.nio.file.StandardCopyOption
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertSame
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements

// Robolectric's default Os.rename is a no-op; exercise filesystem replacement.
@Implements(Os::class)
class AtomicRenameShadow {
    companion object {
        @JvmStatic
        @Implementation
        fun rename(source: String, destination: String) {
            try {
                Files.move(
                    Paths.get(source),
                    Paths.get(destination),
                    StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING,
                )
            } catch (error: IOException) {
                throw ErrnoException("rename", 5, error)
            }
        }
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], shadows = [AtomicRenameShadow::class])
class AtomicFileConversionTest {
    @get:Rule
    val temporary = TemporaryFolder()

    @Test
    fun conversionReplacesDestinationOnlyAfterSuccess() {
        val input = temporary.newFile("input.txt").apply { writeText("Hello") }
        val output = temporary.newFile("output.md").apply { writeText("previous") }

        ApiFormatFix.formatFile(RuntimeEnvironment.getApplication(), input, output)

        assertEquals("Hello\n", output.readText())
        assertEquals(setOf("input.txt", "output.md"), temporary.root.list()!!.toSet())
    }

    @Test
    fun malformedAndOversizedInputsPreserveExistingDestination() {
        val input = temporary.newFile("input.docx").apply { writeText("invalid archive") }
        val output = temporary.newFile("output.md").apply { writeText("previous") }
        val context = RuntimeEnvironment.getApplication()

        assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatFile(context, input, output)
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.formatFile(context, input, output, resourceLimits = ResourceLimits(maxInputBytes = 2))
        }

        assertEquals("previous", output.readText())
        assertEquals(setOf("input.docx", "output.md"), temporary.root.list()!!.toSet())
    }

    @Test
    fun sameInputAndOutputFileIsSafeAndMissingParentFails() {
        val context = RuntimeEnvironment.getApplication()
        val input = temporary.newFile("input.md").apply { writeText("# Title") }
        ApiFormatFix.formatFile(context, input, input)
        assertEquals("# Title\n", input.readText())

        val missingParentOutput = temporary.root.resolve("missing").resolve("output.md")
        assertThrows(IOException::class.java) {
            ApiFormatFix.formatFile(context, input, missingParentOutput)
        }
        assertFalse(missingParentOutput.exists())
        assertEquals("# Title\n", input.readText())
    }

    @Test
    fun writeAndCloseFailuresCloseStreamsAndPreserveDestination() {
        val output = temporary.newFile("output.md").apply { writeText("previous") }
        val previous = output.readBytes()
        for (failOnClose in listOf(false, true)) {
            var closed = false
            val failure = IOException(if (failOnClose) "close failure" else "write failure")
            val thrown = assertThrows(IOException::class.java) {
                writeFileAtomically(output, "replacement".toByteArray()) { file ->
                    object : FilterOutputStream(file.outputStream()) {
                        override fun write(bytes: ByteArray, offset: Int, length: Int) {
                            if (!failOnClose) {
                                out.write(bytes, offset, 1)
                                throw failure
                            }
                            out.write(bytes, offset, length)
                        }

                        override fun close() {
                            super.close()
                            closed = true
                            if (failOnClose) throw failure
                        }
                    }
                }
            }
            assertSame(failure, thrown)
            assertTrue(closed)
            assertArrayEquals(previous, output.readBytes())
            assertEquals(setOf("output.md"), temporary.root.list()!!.toSet())
        }
    }

    @Test
    fun replacementFailureRemovesTemporaryFile() {
        val directory = temporary.newFolder("output.md")
        val marker = directory.resolve("keep").apply { writeText("original") }
        assertThrows(IOException::class.java) {
            writeFileAtomically(directory, "replacement".toByteArray())
        }
        assertEquals("original", marker.readText())
        assertEquals(setOf("output.md"), temporary.root.list()!!.toSet())
    }
}
