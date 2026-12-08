package com.niktifin47.apiformatfix

import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class DocxTableTest {
    @Test
    fun docxInputExtractsSimpleTableCellsInRowOrderAsParagraphs() {
        val context = RuntimeEnvironment.getApplication()
        val source = docx("""
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Name</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Role</w:t></w:r></w:p></w:tc></w:tr>
<w:tr><w:tc><w:p><w:r><w:t>Ada</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Engineer</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
""")
        val markdown = ApiFormatFix.formatContent(context, source, "docx", "md")
            .toString(Charsets.UTF_8)

        assertEquals("Name\n\nRole\n\nAda\n\nEngineer\n", markdown)
    }

    @Test
    fun docxImageAltTextIsOmittedFromExtractedText() {
        val context = RuntimeEnvironment.getApplication()
        val image = """<w:p><w:r><w:drawing>
<wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">
<wp:docPr id="1" name="image" descr="Hidden alt text"/></wp:inline>
</w:drawing></w:r></w:p>"""
        val source = docx("<w:p><w:r><w:t>Before</w:t></w:r></w:p>$image<w:p><w:r><w:t>After</w:t></w:r></w:p>")
        val markdown = ApiFormatFix.formatContent(context, source, "docx", "md")
            .toString(Charsets.UTF_8)

        assertEquals("Before\n\nAfter\n", markdown)
    }

    private fun docx(body: String): ByteArray {
        val xml = """<?xml version="1.0" encoding="UTF-8"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>$body</w:body></w:document>"""
        return ByteArrayOutputStream().also { output ->
            ZipOutputStream(output).use { zip ->
                zip.putNextEntry(ZipEntry("word/document.xml"))
                zip.write(xml.toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
        }.toByteArray()
    }
}
