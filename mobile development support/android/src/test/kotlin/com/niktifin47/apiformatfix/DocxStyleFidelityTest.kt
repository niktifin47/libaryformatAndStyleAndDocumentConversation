package com.niktifin47.apiformatfix

import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DocxStyleFidelityTest {
    @Test
    fun docxPreservesCustomFontFamilySizeAndTextColors() {
        val context = RuntimeEnvironment.getApplication()
        val template = FormatTemplate("custom", "Inter", 12.5f, 18f, "custom")
        val colors = FormatColorScheme("custom", "#112233", "#445566", "#778899")
        val data = ApiFormatFix.formatContent(
            context,
            "# Heading\n\n**Strong**",
            "md",
            "docx",
            template,
            colors,
        )
        var styles = ""
        var document = ""
        ZipInputStream(ByteArrayInputStream(data)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                val content = zip.readBytes().toString(Charsets.UTF_8)
                when (entry.name) {
                    "word/styles.xml" -> styles = content
                    "word/document.xml" -> document = content
                }
            }
        }

        assertTrue(styles.contains("""w:ascii="Inter" w:hAnsi="Inter""""))
        assertTrue(styles.contains("""<w:color w:val="112233"/><w:sz w:val="25"/>"""))
        assertTrue(styles.contains("""<w:color w:val="445566"/><w:sz w:val="36"/>"""))
        assertTrue(document.contains("""<w:b/><w:color w:val="778899"/>"""))
    }
}
