package com.niktifin47.apiformatfix

import android.system.ErrnoException
import android.system.Os
import java.io.ByteArrayInputStream
import java.io.FilterOutputStream
import java.io.IOException
import java.io.InputStream
import java.nio.charset.CharacterCodingException
import java.nio.file.Files
import java.nio.file.Paths
import java.nio.file.StandardCopyOption
import java.util.Collections
import java.util.Random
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
    fun seededConversionsRemainIndependentAcrossRepeatedOrders() {
        data class Case(val name: String, val source: String, val limit: Long, val succeeds: Boolean)

        val seed = 36309L
        val random = Random(seed)
        val cases = (0 until 8).flatMap { index ->
            val source = "value${random.nextInt(1_000_000)}"
            val size = source.toByteArray(Charsets.UTF_8).size.toLong()
            listOf(
                Case("$index-exact", source, size, true),
                Case("$index-over", source, size - 1, false),
            )
        }
        val shuffled = cases.toMutableList().also { Collections.shuffle(it, Random(seed)) }
        assertTrue("seed $seed must change the case order", shuffled != cases)
        val orders = listOf(cases, shuffled, shuffled.reversed(), shuffled)
        val context = RuntimeEnvironment.getApplication()
        val outcomes = orders.mapIndexed { round, order ->
            order.associate { case ->
                val label = "seed=$seed round=$round case=${case.name}"
                val folder = temporary.newFolder("round-$round-${case.name}")
                val input = folder.resolve("input.txt").apply { writeText(case.source) }
                val output = folder.resolve("output.md").apply { writeText("previous") }
                val limits = ResourceLimits(maxInputBytes = case.limit)
                val result = if (case.succeeds) {
                    ApiFormatFix.formatFile(context, input, output, resourceLimits = limits)
                    assertEquals(label, "${case.source}\n", output.readText())
                    "success:${output.readText()}"
                } else {
                    val error = assertThrows(ResourceLimitException::class.java) {
                        ApiFormatFix.formatFile(context, input, output, resourceLimits = limits)
                    }
                    assertEquals(label, "previous", output.readText())
                    "failure:${error.javaClass.name}"
                }
                assertEquals(label, setOf("input.txt", "output.md"), folder.list()!!.toSet())
                case.name to result
            }
        }
        outcomes.drop(1).forEach { assertEquals("seed=$seed", outcomes.first(), it) }
    }

    @Test
    fun malformedUtf8AtFileBufferBoundaryPreservesDestination() {
        val input = temporary.newFile("input.txt").apply {
            writeBytes(ByteArray(8191) { 'a'.code.toByte() } + byteArrayOf(0xe2.toByte(), 0x82.toByte()))
        }
        val output = temporary.newFile("output.md").apply { writeText("previous") }
        val error = assertThrows(DocumentParseException::class.java) {
            ApiFormatFix.formatFile(RuntimeEnvironment.getApplication(), input, output)
        }
        assertTrue(error.message!!.contains("byte offset 8191"))
        assertTrue(error.cause is CharacterCodingException)
        assertEquals("previous", output.readText())
    }

    @Test
    fun fileInputReadsAtMostOneBytePastLimitAndClosesOnFailure() {
        val input = object : ByteArrayInputStream(ByteArray(20)) {
            var consumed = 0
            var closed = false

            override fun read(bytes: ByteArray, offset: Int, length: Int): Int {
                val count = super.read(bytes, offset, length)
                if (count > 0) consumed += count
                return count
            }

            override fun close() {
                closed = true
                super.close()
            }
        }
        assertThrows(ResourceLimitException::class.java) {
            ApiFormatFix.readFileInput(input, ".txt", ResourceLimits(maxInputBytes = 4))
        }
        assertEquals(5, input.consumed)
        assertTrue(input.closed)

        val failure = IOException("read failure")
        val failingInput = object : InputStream() {
            var closed = false
            override fun read(): Int = throw failure
            override fun close() {
                closed = true
            }
        }
        val thrown = assertThrows(IOException::class.java) {
            ApiFormatFix.readFileInput(failingInput, ".txt", null)
        }
        assertSame(failure, thrown)
        assertTrue(failingInput.closed)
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
    fun cleanupFailuresAreSuppressedOnTheOriginalWriteFailure() {
        val output = temporary.newFile("output.md").apply { writeText("previous") }
        for (throwsSecurityException in listOf(false, true)) {
            val failure = IOException("write failure")
            val thrown = assertThrows(IOException::class.java) {
                writeFileAtomically(
                    output,
                    "replacement".toByteArray(),
                    removeTemporary = {
                        if (throwsSecurityException) throw SecurityException("cleanup denied")
                        false
                    },
                ) { file ->
                    object : FilterOutputStream(file.outputStream()) {
                        override fun write(bytes: ByteArray, offset: Int, length: Int) {
                            throw failure
                        }
                    }
                }
            }
            assertSame(failure, thrown)
            assertEquals(1, thrown.suppressed.size)
            assertTrue(
                if (throwsSecurityException) thrown.suppressed[0] is SecurityException
                else thrown.suppressed[0] is IOException,
            )
            assertEquals("previous", output.readText())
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
