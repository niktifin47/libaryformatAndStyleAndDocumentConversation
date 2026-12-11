package com.niktifin47.apiformatfix

import android.os.Debug
import android.os.SystemClock
import android.util.Log
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.util.Calendar
import java.util.TimeZone
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import kotlin.concurrent.thread
import org.junit.Assert.assertTrue
import org.junit.Test

class PdfResourceBenchmarkInstrumentedTest {
    @Test
    fun measurePdfTextExtractionOnDevice() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val runtime = Runtime.getRuntime()
        val memoryClassMb = context.getSystemService(android.app.ActivityManager::class.java)
            .memoryClass
        Log.i(
            TAG,
            "device_model=${android.os.Build.MODEL} sdk=${android.os.Build.VERSION.SDK_INT} " +
                "abi=${android.os.Build.SUPPORTED_ABIS.firstOrNull()} " +
                "memory_class_mb=$memoryClassMb runtime_max_heap_bytes=${runtime.maxMemory()}",
        )

        for (pageCount in listOf(100, 1000)) {
            val input = syntheticPdf(pageCount, CHARS_PER_PAGE)
            val peakPssBytes = AtomicLong(Debug.getPss().toLong() * 1024)
            val sampling = AtomicBoolean(true)
            val sampler = thread(name = "pdf-resource-sampler", isDaemon = true) {
                while (sampling.get()) {
                    val pssBytes = Debug.getPss().toLong() * 1024
                    peakPssBytes.updateAndGet { current -> maxOf(current, pssBytes) }
                    SystemClock.sleep(SAMPLE_INTERVAL_MS)
                }
            }

            val started = SystemClock.elapsedRealtimeNanos()
            val extracted = try {
                ApiFormatFix.formatContent(context, input, "pdf", "md")
            } finally {
                sampling.set(false)
                sampler.join()
            }
            val elapsedSeconds =
                (SystemClock.elapsedRealtimeNanos() - started) / NANOS_PER_SECOND
            val sampleHash = MessageDigest.getInstance("SHA-256")
                .digest(input)
                .joinToString("") { byte -> "%02x".format(byte) }

            assertTrue("PDF extraction returned no text for $pageCount pages", extracted.isNotEmpty())
            Log.i(
                TAG,
                "pages=$pageCount chars_per_page=$CHARS_PER_PAGE input_bytes=${input.size} " +
                    "input_sha256=$sampleHash extracted_characters=${extracted.size} " +
                    "elapsed_seconds=$elapsedSeconds peak_process_pss_bytes=${peakPssBytes.get()}",
            )
        }
    }

    private fun syntheticPdf(pageCount: Int, charsPerPage: Int): ByteArray {
        val text = buildString(charsPerPage) {
            repeat(charsPerPage) { index -> append(ALPHABET[index % ALPHABET.length]) }
        }
        return PDDocument().use { document ->
            val fixedTime = Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply {
                set(2000, Calendar.JANUARY, 1, 0, 0, 0)
                set(Calendar.MILLISECOND, 0)
            }
            document.documentInformation.creationDate = fixedTime
            document.documentInformation.modificationDate = fixedTime
            document.documentInformation.title = "Synthetic PDF resource benchmark"

            repeat(pageCount) {
                val page = PDPage()
                document.addPage(page)
                PDPageContentStream(document, page).use { stream ->
                    stream.beginText()
                    stream.setFont(PDType1Font.HELVETICA, 6f)
                    stream.newLineAtOffset(36f, 720f)
                    text.chunked(TEXT_CHUNK_SIZE).forEach { line ->
                        stream.showText(line)
                        stream.newLineAtOffset(0f, -LINE_HEIGHT)
                    }
                    stream.endText()
                }
            }
            ByteArrayOutputStream().also(document::save).toByteArray()
        }
    }

    private companion object {
        const val TAG = "PdfResourceBenchmark"
        const val CHARS_PER_PAGE = 2048
        const val TEXT_CHUNK_SIZE = 120
        const val LINE_HEIGHT = 9f
        const val SAMPLE_INTERVAL_MS = 5L
        const val NANOS_PER_SECOND = 1_000_000_000.0
        const val ALPHABET = "abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789"
    }
}
