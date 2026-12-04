package com.niktifin47.apiformatfix

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.text.PDFTextStripper
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class OklchInstrumentedTest {
    @Test
    fun sharedReferenceVectorsConvertOnDevice() {
        val assets = InstrumentationRegistry.getInstrumentation().context.assets
        val fixture = assets.open("oklch.json").bufferedReader().use { it.readText() }
        val vectors = JSONObject(fixture).getJSONArray("vectors")
        assertTrue("Shared reference vectors are empty", vectors.length() > 0)
        for (index in 0 until vectors.length()) {
            val vector = vectors.getJSONObject(index)
            val color = OklchColor(vector.getDouble("l"), vector.getDouble("c"), vector.getDouble("h"))
            assertEquals(vector.getString("name"), vector.getString("hex"), color.toHex())
        }
    }

    @Test
    fun invalidComponentsFailOnDevice() {
        val invalid = listOf(
            Triple(-0.1, 0.0, 0.0),
            Triple(1.1, 0.0, 0.0),
            Triple(0.5, -0.1, 0.0),
            Triple(Double.NaN, 0.0, 0.0),
            Triple(0.5, Double.POSITIVE_INFINITY, 0.0),
            Triple(0.5, 0.0, Double.NEGATIVE_INFINITY),
        )
        invalid.forEach { (lightness, chroma, hue) ->
            assertThrows(IllegalArgumentException::class.java) { OklchColor(lightness, chroma, hue) }
        }
    }

    @Test
    fun exportedPaletteRendersWithoutChangingSource() {
        val palette = OklchPalette(
            "custom",
            OklchColor(0.5, 0.0, 123.0),
            OklchColor(0.7, 0.1, 180.0),
            OklchColor(0.6, 0.4, 30.0),
            OklchColor(0.75, 0.3, 260.0),
        )
        val snapshot = palette.toColorScheme()
        assertEquals(FormatColorScheme("custom", "#636363", "#4bb3a1", "#ee1300", "#7daeff"), snapshot)
        val template = FormatTemplate("custom", "Arial", 11f, 16f, "custom")
        val source = "# Heading **accent**\n\nBody **accent**"
        val html = ApiFormatFix.formatText(source, "md", "html", template, snapshot)
        assertTrue(html.contains("<h1>Heading <strong>accent</strong></h1>"))
        for (color in listOf(snapshot.text, snapshot.heading, snapshot.accent, snapshot.background)) {
            assertTrue("HTML missing $color", html.contains(color))
        }

        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val docx = ApiFormatFix.formatContent(context, source, "md", "docx", template, snapshot)
        val parts = mutableMapOf<String, String>()
        ZipInputStream(ByteArrayInputStream(docx)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                if (entry.name == "word/document.xml" || entry.name == "word/styles.xml") {
                    parts[entry.name] = zip.readBytes().toString(Charsets.UTF_8)
                }
            }
        }
        val xml = parts.values.joinToString("").lowercase()
        for (color in listOf("636363", "4bb3a1", "ee1300", "7daeff")) {
            assertTrue("DOCX missing $color", xml.contains(color))
        }
        val pdf = ApiFormatFix.formatContent(context, source, "md", "pdf", template, snapshot)
        PDDocument.load(ByteArrayInputStream(pdf)).use {
            val text = PDFTextStripper().getText(it)
            assertTrue(text.contains("Heading accent"))
            assertTrue(text.contains("Body accent"))
        }
        assertEquals(180.0, palette.heading.hue, 0.0)
        assertEquals(0.4, palette.accent.chroma, 0.0)
        assertEquals("#636363", palette.copy(heading = palette.text).heading.toHex())
        assertEquals("#4bb3a1", palette.heading.toHex())
    }
}
