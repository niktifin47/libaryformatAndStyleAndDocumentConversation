package com.niktifin47.apiformatfix

import android.content.Context
import android.os.Build
import android.system.ErrnoException
import android.system.Os
import android.util.Xml
import com.tom_roush.pdfbox.android.PDFBoxConfig
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader
import com.tom_roush.pdfbox.pdmodel.PDDocument
import com.tom_roush.pdfbox.pdmodel.PDPage
import com.tom_roush.pdfbox.pdmodel.PDPageContentStream
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDColor
import com.tom_roush.pdfbox.pdmodel.graphics.color.PDDeviceRGB
import com.tom_roush.pdfbox.text.PDFTextStripper
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.io.Writer
import java.nio.ByteBuffer
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.util.Collections
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream
import kotlin.math.max
import kotlin.math.roundToInt
import org.xmlpull.v1.XmlPullParser
import org.xmlpull.v1.XmlPullParserException

private const val MAX_ZIP_COMPRESSION_RATIO = 900L
private const val MAX_ZIP_ENTRIES = 10_000
private const val MAX_ZIP_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024
private const val MAX_XML_NESTING_DEPTH = 256

internal fun writeFileAtomically(
    destination: File,
    data: ByteArray,
    removeTemporary: (File) -> Boolean = { it.delete() },
    openOutput: (File) -> OutputStream = { it.outputStream() },
) {
    val target = destination.absoluteFile
    val parent = target.parentFile ?: throw IOException("Output file must have a parent directory.")
    val temporary = File.createTempFile(".api-format-fix-", ".tmp", parent)
    try {
        openOutput(temporary).use { it.write(data) }
        try {
            Os.rename(temporary.path, target.path)
        } catch (error: ErrnoException) {
            throw IOException("Could not replace the output file.", error)
        }
    } catch (error: Throwable) {
        try {
            if (!removeTemporary(temporary) && temporary.exists()) {
                error.addSuppressed(IOException("Could not remove the temporary output file."))
            }
        } catch (cleanupError: SecurityException) {
            error.addSuppressed(cleanupError)
        }
        throw error
    }
}

/**
 * Caller-supplied limits on input bytes, extracted text, PDF pages, and archive expansion.
 * `null` leaves built-in safeguards in place. These limits are not a parser sandbox.
 */
data class ResourceLimits(
    val maxInputBytes: Long? = null,
    val maxPdfPages: Int? = null,
    val maxTextChars: Int? = null,
    val maxDecompressedBytes: Long? = null,
    val maxTotalDecompressedBytes: Long? = null,
) {
    init {
        if (maxInputBytes != null && maxInputBytes <= 0) {
            throw InvalidOptionException("maxInputBytes must be a positive integer when set.")
        }
        if (maxPdfPages != null && maxPdfPages <= 0) {
            throw InvalidOptionException("maxPdfPages must be a positive integer when set.")
        }
        if (maxTextChars != null && maxTextChars <= 0) {
            throw InvalidOptionException("maxTextChars must be a positive integer when set.")
        }
        if (maxDecompressedBytes != null && maxDecompressedBytes <= 0) {
            throw InvalidOptionException(
                "maxDecompressedBytes must be a positive integer when set.",
            )
        }
        if (maxTotalDecompressedBytes != null && maxTotalDecompressedBytes <= 0) {
            throw InvalidOptionException(
                "maxTotalDecompressedBytes must be a positive integer when set.",
            )
        }
    }
}

/** A built-in or caller-configured resource limit was exceeded. */
class ResourceLimitException(message: String) : IllegalArgumentException(message)

/** A document cannot be parsed or its text cannot be represented as valid DOCX XML. */
class DocumentParseException(message: String, cause: Throwable? = null) :
    IllegalArgumentException(message, cause)

/** The requested input or output format is not supported on Android. */
class UnsupportedFormatException(message: String) : IllegalArgumentException(message)

/** A preset, color scheme, style value, or resource limit is invalid. */
class InvalidOptionException(message: String) : IllegalArgumentException(message)

/** An invisible or control character found in one extracted text block. */
data class HiddenCharacterFinding(
    val blockIndex: Int,
    val offset: Int,
    val codepoint: String,
    val name: String,
)

/** Read/write support for a normalized format extension. */
data class FormatCapability(
    val extension: String,
    val canRead: Boolean,
    val canWrite: Boolean,
)

/** Named styling preset with font sizes in points and a default color scheme. */
data class FormatTemplate(
    val name: String,
    val fontFamily: String,
    val fontSizePt: Float,
    val headingSizePt: Float,
    val colorScheme: String,
)

/** Named six-digit hexadecimal colors for document styling. */
data class FormatColorScheme(
    val name: String,
    val text: String,
    val heading: String,
    val accent: String,
    val background: String = "#ffffff",
)

private data class DocumentBlock(
    val kind: String,
    val text: String,
    val listGroup: String? = null,
    val listStart: Int? = null,
)

private data class NumberingDefinition(val kind: String, val start: Int)
private data class NumberingOverride(val kind: String? = null, val start: Int? = null)
private data class NumberingList(
    var abstractId: String? = null,
    val overrides: MutableMap<Int, NumberingOverride> = mutableMapOf(),
)

private data class DocumentStyle(val template: FormatTemplate, val colors: FormatColorScheme)

private data class DocxZipEntry(
    val name: String,
    val offset: Int,
    val method: Int,
    val compressedSize: Long,
    val uncompressedSize: Long,
    val crc: Long,
)

/** Convert and inspect extracted document text in an Android application. */
object ApiFormatFix {
    private val supportedInputs = setOf(".md", ".cv", ".txt", ".docx", ".pdf")
    private val supportedOutputs = setOf(".md", ".cv", ".html", ".docx", ".pdf")
    private val textFormats = setOf(".md", ".cv", ".txt")
    private val headingPattern = Regex("^(#{1,6})\\s+(.+?)\\s*#*\\s*$")
    private val listPattern = Regex("^\\s*([-*+]|\\d+[.)])\\s+(.+?)\\s*$")
    private val fontPattern = Regex("[A-Za-z0-9 ,'-]+")
    private val colorPattern = Regex("#[0-9a-fA-F]{6}")
    private const val MAX_ZIP_ENTRIES = 10_000
    private const val MAX_ZIP_CENTRAL_DIRECTORY_BYTES = 16 * 1024 * 1024
    private const val WORD_NAMESPACE =
        "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    private val formatCapabilities: Map<String, FormatCapability> =
        Collections.unmodifiableMap(
            (supportedInputs + supportedOutputs)
                .sorted()
                .associateWith { extension ->
                    FormatCapability(
                        extension = extension,
                        canRead = extension in supportedInputs,
                        canWrite = extension in supportedOutputs,
                    )
                },
        )

    /** Built-in templates keyed by preset name. */
    val templates = mapOf(
        "formal" to FormatTemplate("formal", "Times New Roman", 11f, 16f, "navy"),
        "friendly" to FormatTemplate("friendly", "Arial", 11f, 16f, "teal"),
    )

    /** Built-in colors keyed by scheme name. */
    val colorSchemes = mapOf(
        "navy" to FormatColorScheme("navy", "#202124", "#17365d", "#345f8c"),
        "teal" to FormatColorScheme("teal", "#263238", "#00695c", "#ef6c57"),
    )

    /** Read-only format capabilities keyed by extension, including the leading dot. */
    @JvmStatic
    fun getFormatCapabilities(): Map<String, FormatCapability> = formatCapabilities

    /**
     * Convert Markdown, CV, or plain text to Markdown, CV, or HTML without a [Context].
     * Suspicious characters are preserved unless [removeHiddenCharacters] is enabled.
     * @throws ResourceLimitException if a resource limit is exceeded.
     */
    @JvmStatic
    fun formatText(
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        preset: String = "formal",
        colorScheme: String? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): String = formatTextWithStyle(
        inputData,
        inputFormat,
        outputFormat,
        resolveStyle(preset, colorScheme),
        resourceLimits,
        removeHiddenCharacters,
    )

    /** Convert text as in [formatText], using a custom template and optional custom colors. */
    @JvmStatic
    fun formatText(
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        preset: FormatTemplate,
        colorScheme: FormatColorScheme? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): String = formatTextWithStyle(
        inputData,
        inputFormat,
        outputFormat,
        resolveStyle(preset, colorScheme),
        resourceLimits,
        removeHiddenCharacters,
    )

    private fun formatTextWithStyle(
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        style: DocumentStyle,
        resourceLimits: ResourceLimits?,
        removeHiddenCharacters: Boolean,
    ): String {
        val inputSuffix = normalizeSuffix(inputFormat)
        val outputSuffix = normalizeSuffix(outputFormat)
        if (inputSuffix !in textFormats) {
            throw UnsupportedFormatException(
                "Text input supports only .md, .cv, and .txt formats.",
            )
        }
        if (outputSuffix !in setOf(".md", ".cv", ".html")) {
            throw UnsupportedFormatException(
                "Text output supports only .md, .cv, and .html formats; use formatContent for DOCX/PDF.",
            )
        }
        val inputSize = inputData.toByteArray(Charsets.UTF_8).size.toLong()
        checkInputSize(inputSize, inputSuffix, resourceLimits)
        var document = parseMarkdown(inputData)
        checkTextSize(document, inputSuffix, resourceLimits)
        if (removeHiddenCharacters) {
            document = removeSuspiciousCharacters(document)
        }
        return renderText(
            document,
            outputSuffix,
            style,
            escapeMarkup = inputSuffix !in setOf(".md", ".cv"),
        )
    }

    /**
     * Convert a Markdown, CV, or plain-text string; text outputs are UTF-8 bytes.
     * DOCX rejects XML-forbidden characters after optional hidden-character cleanup.
     */
    @JvmStatic
    fun formatContent(
        context: Context,
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        preset: String = "formal",
        colorScheme: String? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): ByteArray {
        if (normalizeSuffix(inputFormat) !in textFormats) {
            throw UnsupportedFormatException(
                "String input supports only .md, .cv, and .txt formats.",
            )
        }
        return formatContentWithStyle(
            context,
            inputData,
            inputFormat,
            outputFormat,
            resolveStyle(preset, colorScheme),
            resourceLimits,
            removeHiddenCharacters,
        )
    }

    /** Convert a string with a custom template and optional custom colors. */
    @JvmStatic
    fun formatContent(
        context: Context,
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        preset: FormatTemplate,
        colorScheme: FormatColorScheme? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): ByteArray {
        if (normalizeSuffix(inputFormat) !in textFormats) {
            throw UnsupportedFormatException(
                "String input supports only .md, .cv, and .txt formats.",
            )
        }
        return formatContentWithStyle(
            context,
            inputData,
            inputFormat,
            outputFormat,
            resolveStyle(preset, colorScheme),
            resourceLimits,
            removeHiddenCharacters,
        )
    }

    /**
     * Convert bytes; accepts UTF-8 text, DOCX, or PDF. Text outputs are UTF-8 bytes.
     * Call [getFormatCapabilities] to check read/write support before converting.
     * @throws DocumentParseException if the document cannot be parsed.
     * @throws ResourceLimitException if a resource limit is exceeded.
     */
    @JvmStatic
    fun formatContent(
        context: Context,
        inputData: ByteArray,
        inputFormat: String,
        outputFormat: String,
        preset: String = "formal",
        colorScheme: String? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): ByteArray = formatContentWithStyle(
        context,
        inputData,
        inputFormat,
        outputFormat,
        resolveStyle(preset, colorScheme),
        resourceLimits,
        removeHiddenCharacters,
    )

    /**
     * Convert a file using its extension and atomically replace [outputFile] after
     * conversion and writing succeed. Inputs and outputs are buffered in memory.
     * Callers must constrain untrusted paths and handle I/O errors.
     */
    @JvmStatic
    fun formatFile(
        context: Context,
        inputFile: File,
        outputFile: File,
        preset: String = "formal",
        colorScheme: String? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ) {
        val inputFormat = inputFile.extension
        val outputFormat = outputFile.extension
        val suffix = normalizeSuffix(inputFormat)
        val inputData = readFileInput(inputFile.inputStream(), suffix, resourceLimits)
        val result = formatContent(
            context, inputData, inputFormat, outputFormat, preset, colorScheme,
            resourceLimits, removeHiddenCharacters,
        )
        writeFileAtomically(outputFile, result)
    }

    @JvmSynthetic
    internal fun readFileInput(
        input: InputStream,
        suffix: String,
        resourceLimits: ResourceLimits?,
    ): ByteArray =
        input.use {
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
            var total = 0L
            val maximum = resourceLimits?.maxInputBytes
            while (true) {
                val remaining = maximum?.minus(total)
                val readSize = if (remaining != null && remaining < buffer.size) {
                    (remaining + 1).toInt()
                } else {
                    buffer.size
                }
                val count = it.read(buffer, 0, readSize)
                if (count < 0) break
                total += count
                checkInputSize(total, suffix, resourceLimits)
                output.write(buffer, 0, count)
            }
            output.toByteArray()
        }

    /** Convert bytes with a custom template and optional custom colors. */
    @JvmStatic
    fun formatContent(
        context: Context,
        inputData: ByteArray,
        inputFormat: String,
        outputFormat: String,
        preset: FormatTemplate,
        colorScheme: FormatColorScheme? = null,
        resourceLimits: ResourceLimits? = null,
        removeHiddenCharacters: Boolean = false,
    ): ByteArray = formatContentWithStyle(
        context,
        inputData,
        inputFormat,
        outputFormat,
        resolveStyle(preset, colorScheme),
        resourceLimits,
        removeHiddenCharacters,
    )

    private fun formatContentWithStyle(
        context: Context,
        inputData: String,
        inputFormat: String,
        outputFormat: String,
        style: DocumentStyle,
        resourceLimits: ResourceLimits?,
        removeHiddenCharacters: Boolean,
    ): ByteArray {
        if (normalizeSuffix(outputFormat) != ".docx") {
            return formatContentWithStyle(
                context, inputData.toByteArray(Charsets.UTF_8), inputFormat, outputFormat,
                style, resourceLimits, removeHiddenCharacters,
            )
        }
        // Parse before encoding so invalid UTF-16 cannot silently become '?' in DOCX.
        val suffix = normalizeSuffix(inputFormat)
        checkInputSize(inputData.toByteArray(Charsets.UTF_8).size.toLong(), suffix, resourceLimits)
        var document = parseMarkdown(inputData)
        checkTextSize(document, suffix, resourceLimits)
        if (removeHiddenCharacters) document = removeSuspiciousCharacters(document)
        return renderDocx(document, style)
    }

    private fun formatContentWithStyle(
        context: Context,
        inputData: ByteArray,
        inputFormat: String,
        outputFormat: String,
        style: DocumentStyle,
        resourceLimits: ResourceLimits?,
        removeHiddenCharacters: Boolean,
    ): ByteArray {
        val inputSuffix = normalizeSuffix(inputFormat)
        val outputSuffix = normalizeSuffix(outputFormat)
        if (inputSuffix !in supportedInputs) {
            throw UnsupportedFormatException(
                "Unsupported input format ${inputSuffix.ifEmpty { "(no extension)" }}.",
            )
        }
        if (outputSuffix !in supportedOutputs) {
            throw UnsupportedFormatException(
                "Unsupported output format ${outputSuffix.ifEmpty { "(no extension)" }}.",
            )
        }

        var document = parseDocument(context, inputData, inputSuffix, resourceLimits)
        if (removeHiddenCharacters) {
            document = removeSuspiciousCharacters(document)
        }
        return when (outputSuffix) {
            ".md", ".cv" -> renderMarkdown(
                document,
                escapeMarkup = inputSuffix !in setOf(".md", ".cv"),
            ).toByteArray(Charsets.UTF_8)
            ".html" -> renderHtml(document, style).toByteArray(Charsets.UTF_8)
            ".docx" -> renderDocx(document, style)
            else -> renderPdf(context, document, style)
        }
    }

    private fun normalizeSuffix(format: String): String {
        val normalized = format.lowercase()
        return if (normalized.isEmpty() || normalized.startsWith(".")) normalized else ".$normalized"
    }

    private fun decodeUtf8(data: ByteArray, inputSuffix: String): String {
        val buffer = ByteBuffer.wrap(data)
        return try {
            Charsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(buffer)
                .toString()
        } catch (error: CharacterCodingException) {
            throw DocumentParseException(
                "Could not decode ${inputSuffix.uppercase()} document as UTF-8 " +
                    "at byte offset ${buffer.position()}.",
                error,
            )
        }
    }

    /** Find suspicious invisible/control characters in Markdown, CV, or plain text. */
    @JvmStatic
    fun inspectText(
        inputData: String,
        inputFormat: String,
        resourceLimits: ResourceLimits? = null,
    ): List<HiddenCharacterFinding> {
        val suffix = normalizeSuffix(inputFormat)
        if (suffix !in textFormats) {
            throw UnsupportedFormatException(
                "Text input supports only .md, .cv, and .txt formats.",
            )
        }
        checkInputSize(inputData.toByteArray(Charsets.UTF_8).size.toLong(), suffix, resourceLimits)
        val document = parseMarkdown(inputData)
        checkTextSize(document, suffix, resourceLimits)
        return inspectDocument(document)
    }

    /** Inspect a Markdown, CV, or plain-text string for suspicious characters. */
    @JvmStatic
    fun inspectContent(
        context: Context,
        inputData: String,
        inputFormat: String,
        resourceLimits: ResourceLimits? = null,
    ): List<HiddenCharacterFinding> {
        val suffix = normalizeSuffix(inputFormat)
        if (suffix !in textFormats) {
            throw UnsupportedFormatException(
                "String input supports only .md, .cv, and .txt formats.",
            )
        }
        return inspectContent(
            context,
            inputData.toByteArray(Charsets.UTF_8),
            suffix,
            resourceLimits,
        )
    }

    /** Inspect extracted text from UTF-8 text bytes, DOCX, or PDF for suspicious characters. */
    @JvmStatic
    fun inspectContent(
        context: Context,
        inputData: ByteArray,
        inputFormat: String,
        resourceLimits: ResourceLimits? = null,
    ): List<HiddenCharacterFinding> {
        val suffix = normalizeSuffix(inputFormat)
        if (suffix !in supportedInputs) {
            throw UnsupportedFormatException(
                "Unsupported input format ${suffix.ifEmpty { "(no extension)" }}.",
            )
        }
        return inspectDocument(parseDocument(context, inputData, suffix, resourceLimits))
    }

    private fun parseDocument(
        context: Context,
        inputData: ByteArray,
        suffix: String,
        resourceLimits: ResourceLimits?,
    ): List<DocumentBlock> {
        checkInputSize(inputData.size.toLong(), suffix, resourceLimits)
        val document = when (suffix) {
            in textFormats -> parseMarkdown(decodeUtf8(inputData, suffix))
            ".docx" -> parseDocx(inputData, resourceLimits)
            else -> parsePdf(context, inputData, resourceLimits)
        }
        checkTextSize(document, suffix, resourceLimits)
        return document
    }

    private fun checkInputSize(size: Long, suffix: String, limits: ResourceLimits?) {
        val maximum = limits?.maxInputBytes ?: return
        if (size > maximum) {
            throw ResourceLimitException(
                "${suffix.uppercase(Locale.ROOT)} input exceeds configured maxInputBytes ($maximum).",
            )
        }
    }

    private fun checkTextSize(document: List<DocumentBlock>, suffix: String, limits: ResourceLimits?) {
        val maximum = limits?.maxTextChars ?: return
        var textSize = 0L
        for (block in document) {
            textSize += block.text.codePointCount(0, block.text.length)
            if (textSize > maximum) {
                throw ResourceLimitException(
                    "${suffix.uppercase(Locale.ROOT)} input extracts more than the configured " +
                        "maxTextChars ($maximum).",
                )
            }
        }
    }

    private fun inspectDocument(document: List<DocumentBlock>): List<HiddenCharacterFinding> =
        buildList {
            document.forEachIndexed { blockIndex, block ->
                var utf16Offset = 0
                var codePointOffset = 0
                while (utf16Offset < block.text.length) {
                    val codePoint = block.text.codePointAt(utf16Offset)
                    if (isSuspicious(codePoint)) {
                        add(
                            HiddenCharacterFinding(
                                blockIndex = blockIndex,
                                offset = codePointOffset,
                                codepoint = "U+${codePoint.toString(16).uppercase(Locale.ROOT).padStart(4, '0')}",
                                name = Character.getName(codePoint) ?: "UNNAMED CONTROL CHARACTER",
                            ),
                        )
                    }
                    utf16Offset += Character.charCount(codePoint)
                    codePointOffset++
                }
            }
        }

    private fun removeSuspiciousCharacters(
        document: List<DocumentBlock>,
    ): List<DocumentBlock> = document.map { block ->
        val cleaned = StringBuilder()
        var offset = 0
        while (offset < block.text.length) {
            val codePoint = block.text.codePointAt(offset)
            val isWhitespace = Character.isWhitespace(codePoint) || Character.isSpaceChar(codePoint)
            when {
                codePoint == 0x200D -> cleaned.appendCodePoint(codePoint)
                isSuspicious(codePoint) && isWhitespace -> cleaned.append(' ')
                isSuspicious(codePoint) -> Unit
                else -> cleaned.appendCodePoint(codePoint)
            }
            offset += Character.charCount(codePoint)
        }
        block.copy(text = cleaned.toString())
    }

    private fun isSuspicious(codePoint: Int): Boolean {
        if (codePoint == 0x09 || codePoint == 0x0A || codePoint == 0x0D ||
            codePoint == 0x20 || codePoint == 0x200D
        ) {
            return false
        }
        val category = Character.getType(codePoint)
        return Character.isWhitespace(codePoint) ||
            Character.isSpaceChar(codePoint) ||
            category == Character.CONTROL.toInt() ||
            category == Character.FORMAT.toInt() ||
            category == Character.SURROGATE.toInt()
    }

    private fun resolveStyle(preset: String, colorScheme: String?): DocumentStyle {
        val template = templates[preset] ?: throw InvalidOptionException(
            "Unknown preset '$preset'. Choose from: ${templates.keys.joinToString()}",
        )
        val colors = colorSchemes[colorScheme ?: template.colorScheme]
            ?: throw InvalidOptionException(
                "Unknown color scheme '${colorScheme ?: template.colorScheme}'. " +
                    "Choose from: ${colorSchemes.keys.joinToString()}",
            )
        return resolveStyle(template, colors)
    }

    private fun resolveStyle(
        template: FormatTemplate,
        colors: FormatColorScheme?,
    ): DocumentStyle {
        if (!fontPattern.matches(template.fontFamily)) {
            throw InvalidOptionException("Invalid font family.")
        }
        if (!template.fontSizePt.isFinite() || template.fontSizePt <= 0) {
            throw InvalidOptionException("Font size must be a positive finite number.")
        }
        if (!template.headingSizePt.isFinite() || template.headingSizePt <= 0) {
            throw InvalidOptionException("Heading size must be a positive finite number.")
        }
        val selectedColors = colors ?: colorSchemes[template.colorScheme]
            ?: throw InvalidOptionException(
                "Unknown color scheme '${template.colorScheme}'. " +
                    "Choose from: ${colorSchemes.keys.joinToString()}",
            )
        if (
            !listOf(
                selectedColors.text,
                selectedColors.heading,
                selectedColors.accent,
                selectedColors.background,
            )
                .all(colorPattern::matches)
        ) {
            throw InvalidOptionException(
                "Color values must be six-digit hexadecimal colors, such as #17365d.",
            )
        }
        return DocumentStyle(template, selectedColors)
    }

    private fun parseMarkdown(text: String): List<DocumentBlock> {
        val blocks = mutableListOf<DocumentBlock>()
        val paragraph = mutableListOf<String>()

        fun flushParagraph() {
            if (paragraph.isNotEmpty()) {
                blocks += DocumentBlock("paragraph", paragraph.joinToString(" "))
                paragraph.clear()
            }
        }

        for (line in text.lines()) {
            val stripped = line.trim()
            if (stripped.isEmpty()) {
                flushParagraph()
                continue
            }
            val heading = headingPattern.matchEntire(stripped)
            if (heading != null) {
                flushParagraph()
                blocks += DocumentBlock("heading${heading.groupValues[1].length}", heading.groupValues[2])
                continue
            }
            val listItem = listPattern.matchEntire(line)
            if (listItem != null) {
                flushParagraph()
                val marker = listItem.groupValues[1]
                val kind = if (marker.first().isDigit()) "ordered_item" else "list_item"
                blocks += DocumentBlock(kind, listItem.groupValues[2])
                continue
            }
            paragraph += stripped
        }
        flushParagraph()
        return blocks
    }

    private fun renderText(
        document: List<DocumentBlock>,
        suffix: String,
        style: DocumentStyle,
        escapeMarkup: Boolean = false,
    ): String = if (suffix == ".html") renderHtml(document, style) else renderMarkdown(document, escapeMarkup)

    private fun renderMarkdown(document: List<DocumentBlock>, escapeMarkup: Boolean = false): String {
        val output = mutableListOf<String>()
        var listKind: String? = null
        var listGroup: String? = null
        var orderedNumber = 0
        for (block in document) {
            val text = if (escapeMarkup) escapeMarkdownText(block.text) else block.text
            if (block.kind == "list_item" || block.kind == "ordered_item") {
                if (listKind != block.kind || listGroup != block.listGroup) {
                    if (listKind != null) output += ""
                    listKind = block.kind
                    listGroup = block.listGroup
                    orderedNumber = (block.listStart ?: 1) - 1
                }
                if (block.kind == "ordered_item") {
                    orderedNumber++
                    output += "$orderedNumber. $text"
                } else {
                    output += "- $text"
                }
                continue
            }
            if (listKind != null) {
                output += ""
                listKind = null
                listGroup = null
            }
            if (block.kind.startsWith("heading")) {
                val level = block.kind.removePrefix("heading").toInt()
                output += "${"#".repeat(level)} $text"
                output += ""
            } else {
                output += text
                output += ""
            }
        }
        return output.joinToString("\n").trimEnd().let { if (it.isEmpty()) "" else "$it\n" }
    }

    private fun escapeMarkdownText(text: String): String = buildString(text.length) {
        for (character in text) {
            if ("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~".contains(character)) append('\\')
            append(character)
        }
    }

    private fun renderHtml(document: List<DocumentBlock>, style: DocumentStyle): String {
        val output = mutableListOf<String>()
        var listKind: String? = null
        var listGroup: String? = null
        for (block in document) {
            if (block.kind == "list_item" || block.kind == "ordered_item") {
                val nextKind = if (block.kind == "ordered_item") "ol" else "ul"
                if (listKind != nextKind || listGroup != block.listGroup) {
                    listKind?.let { output += "</$it>" }
                    val start = if (nextKind == "ol" && block.listStart != null && block.listStart != 1) {
                        """ start="${block.listStart}""""
                    } else {
                        ""
                    }
                    output += "<$nextKind$start>"
                    listKind = nextKind
                    listGroup = block.listGroup
                }
                output += "<li>${inlineHtml(block.text)}</li>"
                continue
            }
            listKind?.let {
                output += "</$it>"
                listKind = null
                listGroup = null
            }
            if (block.kind.startsWith("heading")) {
                val level = block.kind.removePrefix("heading").toInt()
                output += "<h$level>${inlineHtml(block.text)}</h$level>"
            } else {
                output += "<p>${inlineHtml(block.text)}</p>"
            }
        }
        listKind?.let { output += "</$it>" }
        val template = style.template
        val colors = style.colors
        return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Formatted document</title>
  <style>
    body { background: ${colors.background}; color: ${colors.text}; font-family: ${template.fontFamily}, sans-serif;
           font-size: ${template.fontSizePt.toString().removeSuffix(".0")}pt; line-height: 1.5; max-width: 760px; margin: 3rem auto; padding: 0 1rem; }
    h1, h2, h3, h4, h5, h6 { color: ${colors.heading}; font-family: ${template.fontFamily}, sans-serif; }
    a, strong { color: ${colors.accent}; }
    code { background: #f3f4f6; padding: 0.1em 0.25em; }
  </style>
</head>
<body>
${output.joinToString("\n")}
</body>
</html>
"""
    }

    private fun inlineHtml(value: String): String {
        val escaped = value.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\"", "&quot;")
            .replace("'", "&#x27;")
        return escaped
            .replace(Regex("\\*\\*(.+?)\\*\\*"), "<strong>$1</strong>")
            .replace(Regex("\\*(.+?)\\*"), "<em>$1</em>")
            .replace(Regex("`(.+?)`"), "<code>$1</code>")
    }

    private fun parseDocx(data: ByteArray, limits: ResourceLimits?): List<DocumentBlock> {
        val entries = validateZipDirectory(data)
        var documentXml: ByteArray? = null
        var numberingXml: ByteArray? = null
        var totalDecompressedBytes = 0L
        val totalLimit = limits?.maxTotalDecompressedBytes
        try {
            ZipInputStream(ByteArrayInputStream(data)).use { zip ->
                var entryCount = 0
                while (true) {
                    val entry = try {
                        zip.nextEntry
                    } catch (error: IllegalArgumentException) {
                        throw DocumentParseException("Could not read DOCX document: invalid ZIP entry.", error)
                    } ?: break
                    val expected = entries.getOrNull(entryCount++)
                        ?: throw DocumentParseException(
                            "Could not read DOCX document: inconsistent ZIP entry count.",
                        )
                    if (entry.name != expected.name || entry.method != expected.method) {
                        throw DocumentParseException(
                            "Could not read DOCX document: inconsistent ZIP entry metadata.",
                        )
                    }
                    val retained = entry.name == "word/document.xml" ||
                        entry.name == "word/numbering.xml"
                    val sizeLimited = retained || entry.name == "word/styles.xml"
                    val (contents, entrySize) = readEntry(
                        zip,
                        if (sizeLimited) limits?.maxDecompressedBytes else null,
                        totalLimit,
                        totalDecompressedBytes,
                        retained,
                        expected.uncompressedSize,
                    )
                    // API 23 finalizes data-descriptor sizes and CRC when the entry closes.
                    zip.closeEntry()
                    if (entry.compressedSize != expected.compressedSize || entry.crc != expected.crc) {
                        throw DocumentParseException(
                            "Could not read DOCX document: inconsistent ZIP entry metadata.",
                        )
                    }
                    totalDecompressedBytes += entrySize
                    when (entry.name) {
                        "word/document.xml" -> documentXml = contents
                        "word/numbering.xml" -> numberingXml = contents
                    }
                }
                if (entryCount == 0) {
                    throw DocumentParseException(
                        "Could not read DOCX document: invalid ZIP archive.",
                        java.util.zip.ZipException("No ZIP entries."),
                    )
                }
                if (entryCount != entries.size) {
                    throw DocumentParseException("Could not read DOCX document: inconsistent ZIP entry count.")
                }
            }
        } catch (error: IOException) {
            throw DocumentParseException("Could not read DOCX document: invalid ZIP archive.", error)
        }
        val xml = documentXml
            ?: throw DocumentParseException("Could not read DOCX document: missing word/document.xml.")

        try {
            val numbering = numberingXml?.let(::parseNumbering).orEmpty()
            val parser = Xml.newPullParser()
            parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
            parser.setInput(ByteArrayInputStream(xml), "UTF-8")
            val blocks = mutableListOf<DocumentBlock>()
            var extractedChars = 0L
            var insideParagraph = false
            var runDepth = 0
            var ignoredDepth = 0
            var hasNumbering = false
            var numId: String? = null
            var numberingLevel = 0
            var paragraphStyle = ""
            var rootClosed = false
            var paragraphText = StringBuilder()
            fun appendParagraphText(text: String) {
                extractedChars += text.codePointCount(0, text.length)
                checkTextSize(extractedChars, ".docx", limits)
                paragraphText.append(text)
            }
            var event = parser.eventType
            while (event != XmlPullParser.END_DOCUMENT) {
                if (event == XmlPullParser.START_TAG) {
                    if (parser.depth == 1 && rootClosed) {
                        throw XmlPullParserException("Multiple DOCX XML roots.")
                    }
                    checkXmlDepth(parser)
                }
                when {
                    ignoredDepth > 0 -> {
                        if (event == XmlPullParser.END_TAG && parser.depth == ignoredDepth) {
                            ignoredDepth = 0
                        }
                    }
                    event == XmlPullParser.START_TAG -> {
                        when (parser.name) {
                            "del", "txbxContent" -> ignoredDepth = parser.depth
                            "p" -> {
                                insideParagraph = true
                                runDepth = 0
                                hasNumbering = false
                                numId = null
                                numberingLevel = 0
                                paragraphStyle = ""
                                paragraphText = StringBuilder()
                            }
                            "r" -> if (insideParagraph) runDepth = parser.depth
                            "pStyle" -> if (insideParagraph) {
                                paragraphStyle = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                                    ?: ""
                            }
                            "numPr" -> if (insideParagraph) hasNumbering = true
                            "numId" -> if (insideParagraph) {
                                numId = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                            }
                            "ilvl" -> if (insideParagraph) {
                                val value = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                                numberingLevel = value?.toIntOrNull()?.takeIf { it >= 0 } ?: 0
                            }
                            "t" -> if (insideParagraph && runDepth > 0) {
                                appendParagraphText(parser.nextText())
                            }
                            "tab", "ptab" -> if (insideParagraph && runDepth > 0) {
                                appendParagraphText("\t")
                            }
                            "br" -> if (insideParagraph && runDepth > 0) {
                                val type = parser.getAttributeValue(WORD_NAMESPACE, "type")
                                    ?: parser.getAttributeValue(null, "type")
                                if (type == null || type == "textWrapping") appendParagraphText("\n")
                            }
                            "cr" -> if (insideParagraph && runDepth > 0) {
                                appendParagraphText("\n")
                            }
                        }
                    }
                    event == XmlPullParser.END_TAG -> when {
                        parser.name == "r" && parser.depth == runDepth -> runDepth = 0
                        parser.name == "p" && insideParagraph -> {
                            val heading = Regex("heading\\s*(\\d+)", RegexOption.IGNORE_CASE)
                                .find(paragraphStyle)
                            val definition = numId?.let { numbering[it to numberingLevel] }
                            val kind = when {
                                heading != null -> {
                                    val level = try {
                                        heading.groupValues[1].toInt().coerceIn(1, 6)
                                    } catch (error: NumberFormatException) {
                                        throw DocumentParseException(
                                            "Could not read DOCX document: invalid heading level.",
                                            error,
                                        )
                                    }
                                    "heading$level"
                                }
                                definition != null -> definition.kind
                                paragraphStyle.contains("list", ignoreCase = true) || hasNumbering ->
                                    if (paragraphStyle.contains("number", ignoreCase = true) ||
                                        paragraphStyle.contains("ordered", ignoreCase = true)
                                    ) {
                                        "ordered_item"
                                    } else {
                                        "list_item"
                                    }
                                else -> "paragraph"
                            }
                            if (paragraphText.isNotEmpty()) {
                                val listGroup = numId.takeIf {
                                    definition != null && (kind == "list_item" || kind == "ordered_item")
                                }
                                val previous = blocks.lastOrNull()
                                val listStart = if (
                                    kind == "ordered_item" &&
                                    definition != null &&
                                    (previous?.kind != kind || previous.listGroup != listGroup)
                                ) {
                                    definition.start
                                } else {
                                    null
                                }
                                blocks += DocumentBlock(kind, paragraphText.toString(), listGroup, listStart)
                            }
                            insideParagraph = false
                        }
                    }
                }
                if (event == XmlPullParser.END_TAG && parser.depth == 1) rootClosed = true
                event = parser.next()
            }
            requireClosedXmlRoot(rootClosed)
            return blocks
        } catch (error: XmlPullParserException) {
            throw DocumentParseException("Could not read DOCX document: invalid XML.", error)
        } catch (error: IOException) {
            throw DocumentParseException("Could not read DOCX document: error reading XML.", error)
        }
    }

    private fun parseNumbering(xml: ByteArray): Map<Pair<String, Int>, NumberingDefinition> {
        val abstractLevels = mutableMapOf<String, MutableMap<Int, NumberingDefinition>>()
        val numbers = mutableMapOf<String, NumberingList>()
        val resolved = mutableMapOf<Pair<String, Int>, NumberingDefinition>()
        var abstractId: String? = null
        var numberId: String? = null
        var overrideLevel: Int? = null
        var levelIndex: Int? = null
        var levelKind: String? = null
        var levelStart: Int? = null
        var levelIsOverride = false
        try {
            val parser = Xml.newPullParser()
            parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
            parser.setInput(ByteArrayInputStream(xml), "UTF-8")
            var event = parser.eventType
            var rootClosed = false
            while (event != XmlPullParser.END_DOCUMENT) {
                when (event) {
                    XmlPullParser.START_TAG -> {
                        if (parser.depth == 1 && rootClosed) {
                            throw XmlPullParserException("Multiple DOCX XML roots.")
                        }
                        checkXmlDepth(parser)
                        when (parser.name) {
                            "abstractNum" -> {
                                abstractId = parser.getAttributeValue(
                                    WORD_NAMESPACE,
                                    "abstractNumId",
                                ) ?: parser.getAttributeValue(null, "abstractNumId")
                            }
                            "num" -> {
                                numberId = parser.getAttributeValue(WORD_NAMESPACE, "numId")
                                    ?: parser.getAttributeValue(null, "numId")
                                numberId?.let { numbers[it] = NumberingList() }
                                overrideLevel = null
                            }
                            "abstractNumId" -> if (numberId != null) {
                                numbers[numberId]?.abstractId = parser.getAttributeValue(
                                    WORD_NAMESPACE,
                                    "val",
                                ) ?: parser.getAttributeValue(null, "val")
                            }
                            "lvlOverride" -> if (numberId != null) {
                                val value = parser.getAttributeValue(WORD_NAMESPACE, "ilvl")
                                    ?: parser.getAttributeValue(null, "ilvl")
                                overrideLevel = value?.toIntOrNull()?.takeIf { it >= 0 } ?: 0
                            }
                            "lvl" -> {
                                val value = parser.getAttributeValue(WORD_NAMESPACE, "ilvl")
                                    ?: parser.getAttributeValue(null, "ilvl")
                                levelIndex = value?.toIntOrNull()?.takeIf { it >= 0 } ?: overrideLevel ?: 0
                                levelKind = null
                                levelStart = null
                                levelIsOverride = overrideLevel != null
                            }
                            "numFmt" -> if (levelIndex != null) {
                                levelKind = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                            }
                            "start" -> if (levelIndex != null) {
                                val value = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                                levelStart = value?.toIntOrNull()?.takeIf { it > 0 } ?: 1
                            }
                            "startOverride" -> if (numberId != null && overrideLevel != null) {
                                val value = parser.getAttributeValue(WORD_NAMESPACE, "val")
                                    ?: parser.getAttributeValue(null, "val")
                                val start = value?.toIntOrNull()?.takeIf { it > 0 } ?: 1
                                val current = numbers[numberId]?.overrides?.get(overrideLevel)
                                    ?: NumberingOverride()
                                numbers[numberId]?.overrides?.set(
                                    overrideLevel!!,
                                    current.copy(start = start),
                                )
                            }
                        }
                    }
                    XmlPullParser.END_TAG -> when (parser.name) {
                        "lvl" -> {
                            val index = levelIndex
                            if (index != null && levelIsOverride && numberId != null) {
                                val current = numbers[numberId]?.overrides?.get(index)
                                    ?: NumberingOverride()
                                val kind = levelKind?.let {
                                    if (it == "bullet") "list_item" else "ordered_item"
                                }
                                numbers[numberId]?.overrides?.set(
                                    index,
                                    current.copy(kind = kind ?: current.kind, start = current.start ?: levelStart),
                                )
                            } else if (index != null && abstractId != null) {
                                abstractLevels.getOrPut(abstractId!!) { mutableMapOf() }[index] =
                                    NumberingDefinition(
                                        if (levelKind == "bullet") "list_item" else "ordered_item",
                                        levelStart ?: 1,
                                    )
                            }
                            levelIndex = null
                            levelIsOverride = false
                        }
                        "lvlOverride" -> overrideLevel = null
                        "num" -> {
                            val id = numberId
                            if (id != null) {
                                val number = numbers[id]
                                val levels = number?.abstractId?.let(abstractLevels::get)
                                    .orEmpty()
                                    .toMutableMap()
                                number?.overrides?.forEach { (level, override) ->
                                    val base = levels[level] ?: NumberingDefinition("list_item", 1)
                                    levels[level] = NumberingDefinition(
                                        override.kind ?: base.kind,
                                        override.start ?: base.start,
                                    )
                                }
                                levels.forEach { (level, definition) -> resolved[id to level] = definition }
                            }
                            numberId = null
                        }
                        "abstractNum" -> abstractId = null
                    }
                }
                if (event == XmlPullParser.END_TAG && parser.depth == 1) rootClosed = true
                event = parser.next()
            }
            requireClosedXmlRoot(rootClosed)
        } catch (error: XmlPullParserException) {
            throw DocumentParseException("Could not read DOCX document: invalid XML.", error)
        } catch (error: IOException) {
            throw DocumentParseException("Could not read DOCX document: error reading XML.", error)
        }
        return resolved
    }

    private fun validateZipDirectory(data: ByteArray): List<DocxZipEntry> {
        if (data.size < 22) {
            throw DocumentParseException(
                "Could not read DOCX document: truncated ZIP archive (missing end record).",
                java.util.zip.ZipException("Truncated ZIP archive."),
            )
        }
        val lastPossibleOffset = data.size - 22
        val firstPossibleOffset = maxOf(0, lastPossibleOffset - 0xffff)
        var endOffset = -1
        for (offset in lastPossibleOffset downTo firstPossibleOffset) {
            if (readZipUInt32(data, offset) != 0x06054b50L) continue
            val commentLength = readZipUInt16(data, offset + 20)
            if (lastPossibleOffset - offset == commentLength) {
                endOffset = offset
                break
            }
        }
        if (endOffset < 0) {
            throw DocumentParseException(
                "Could not read DOCX document: truncated ZIP archive (missing end record).",
            )
        }
        if (
            readZipUInt16(data, endOffset + 4) != 0 ||
            readZipUInt16(data, endOffset + 6) != 0 ||
            readZipUInt16(data, endOffset + 8) != readZipUInt16(data, endOffset + 10)
        ) {
            throw DocumentParseException("Could not read DOCX document: multi-disk ZIP is unsupported.")
        }

        var entryCount = readZipUInt16(data, endOffset + 10)
        var directorySize = readZipUInt32(data, endOffset + 12)
        var directoryOffset = readZipUInt32(data, endOffset + 16)
        var directoryEnd = endOffset
        val locatorOffset = endOffset - 20
        if (locatorOffset >= 0 && readZipUInt32(data, locatorOffset) == 0x07064b50L) {
            val rawOffset = readZipUInt64(data, locatorOffset + 8)
            val candidates = listOf(
                if (rawOffset <= Int.MAX_VALUE) rawOffset.toInt() else -1,
                locatorOffset - 56,
            )
            var zip64Offset = -1
            for (candidate in candidates) {
                if (candidate < 0 || candidate > locatorOffset - 56) continue
                if (readZipUInt32(data, candidate) != 0x06064b50L) continue
                val recordSize = readZipUInt64(data, candidate + 4)
                if (recordSize < 44 || recordSize != (locatorOffset - candidate - 12).toLong()) {
                    continue
                }
                zip64Offset = candidate
                entryCount = readZipUInt64(data, candidate + 32)
                    .coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
                directorySize = readZipUInt64(data, candidate + 40)
                directoryOffset = readZipUInt64(data, candidate + 48)
                break
            }
            if (zip64Offset < 0) {
                throw DocumentParseException(
                    "Could not read DOCX document: malformed ZIP64 end record.",
                )
            }
            directoryEnd = zip64Offset
        }

        if (entryCount > MAX_ZIP_ENTRIES) {
            throw zipEntryLimit()
        }
        if (directorySize > MAX_ZIP_CENTRAL_DIRECTORY_BYTES) {
            throw ResourceLimitException(
                "DOCX ZIP central directory exceeds maximum size " +
                    "($MAX_ZIP_CENTRAL_DIRECTORY_BYTES bytes).",
            )
        }
        val directoryStart = directoryEnd - directorySize.toInt()
        if (directoryStart < 0 || directoryOffset != directoryStart.toLong()) {
            throw DocumentParseException(
                "Could not read DOCX document: malformed ZIP central directory.",
            )
        }

        var offset = directoryStart
        var actualEntries = 0
        val entries = mutableListOf<DocxZipEntry>()
        while (offset < directoryEnd) {
            val remaining = directoryEnd - offset
            if (remaining < 4) {
                throw DocumentParseException(
                    "Could not read DOCX document: malformed ZIP central directory.",
                )
            }
            val signature = readZipUInt32(data, offset)
            if (signature == 0x05054b50L && remaining >= 6) {
                val signatureSize = readZipUInt16(data, offset + 4)
                if (6 + signatureSize == remaining) {
                    offset = directoryEnd
                    break
                }
            }
            if (signature != 0x02014b50L || remaining < 46) {
                throw DocumentParseException(
                    "Could not read DOCX document: malformed ZIP central directory.",
                )
            }
            val nameLength = readZipUInt16(data, offset + 28)
            val extraLength = readZipUInt16(data, offset + 30)
            val recordSize = 46 + nameLength + extraLength + readZipUInt16(data, offset + 32)
            val nextOffset = offset.toLong() + recordSize
            if (nextOffset > directoryEnd) {
                throw DocumentParseException(
                    "Could not read DOCX document: truncated ZIP central directory.",
                )
            }
            checkZipCompressionRatio(data, offset)
            val flags = readZipUInt16(data, offset + 8)
            val method = readZipUInt16(data, offset + 10)
            if (flags and 1 != 0 || method !in setOf(0, 8)) {
                throw DocumentParseException(
                    "Could not read DOCX document: unsupported ZIP entry.",
                )
            }
            val localOffset = zipLocalHeaderOffset(data, offset, nameLength, extraLength)
            if (localOffset > directoryStart.toLong() - 30) {
                throw DocumentParseException("Could not read DOCX document: malformed ZIP local header.")
            }
            val local = localOffset.toInt()
            val localNameLength = readZipUInt16(data, local + 26)
            val localExtraLength = readZipUInt16(data, local + 28)
            val dataStart = local.toLong() + 30 + localNameLength + localExtraLength
            val compressedSize = readZipUInt32(data, offset + 20)
            if (
                readZipUInt32(data, local) != 0x04034b50L ||
                readZipUInt16(data, local + 6) != flags ||
                readZipUInt16(data, local + 8) != method ||
                localNameLength != nameLength ||
                dataStart + compressedSize > directoryStart ||
                !(0 until nameLength).all { data[local + 30 + it] == data[offset + 46 + it] }
            ) {
                throw DocumentParseException("Could not read DOCX document: inconsistent ZIP entry metadata.")
            }
            val name = try {
                Charsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(data, offset + 46, nameLength))
                    .toString()
            } catch (error: CharacterCodingException) {
                throw DocumentParseException("Could not read DOCX document: invalid ZIP entry name.", error)
            }
            entries += DocxZipEntry(
                name,
                local,
                method,
                compressedSize,
                readZipUInt32(data, offset + 24),
                readZipUInt32(data, offset + 16),
            )
            offset = nextOffset.toInt()
            actualEntries++
            if (actualEntries > MAX_ZIP_ENTRIES) throw zipEntryLimit()
        }
        if (offset != directoryEnd || actualEntries != entryCount) {
            throw DocumentParseException(
                "Could not read DOCX document: inconsistent ZIP central directory.",
            )
        }
        val ordered = entries.sortedBy { it.offset }
        if (ordered.zipWithNext().any { (first, second) -> first.offset == second.offset }) {
            throw DocumentParseException("Could not read DOCX document: duplicate ZIP local header offsets.")
        }
        return ordered
    }

    private fun zipLocalHeaderOffset(data: ByteArray, offset: Int, nameLength: Int, extraLength: Int): Long {
        val localOffset = readZipUInt32(data, offset + 42)
        if (localOffset != 0xffffffffL) return localOffset
        var extra = offset + 46 + nameLength
        val end = extra + extraLength
        while (extra + 4 <= end) {
            val size = readZipUInt16(data, extra + 2)
            if (extra + 4 + size > end) break
            if (readZipUInt16(data, extra) == 1 && size >= 8) {
                return readZipUInt64(data, extra + 4)
            }
            extra += 4 + size
        }
        throw DocumentParseException("Could not read DOCX document: malformed ZIP64 entry offset.")
    }

    private fun checkZipCompressionRatio(data: ByteArray, offset: Int) {
        val compressedSize = readZipUInt32(data, offset + 20)
        val uncompressedSize = readZipUInt32(data, offset + 24)
        if (compressedSize == 0xffffffffL || uncompressedSize == 0xffffffffL) {
            throw ResourceLimitException(
                "DOCX ZIP64 entries cannot be checked against the maximum compression ratio.",
            )
        }
        if (
            uncompressedSize > 0 &&
            (compressedSize == 0L || uncompressedSize > compressedSize * MAX_ZIP_COMPRESSION_RATIO)
        ) {
            throw ResourceLimitException(
                "DOCX ZIP entry exceeds the maximum ZIP compression ratio " +
                    "($MAX_ZIP_COMPRESSION_RATIO:1).",
            )
        }
    }

    private fun requireClosedXmlRoot(rootClosed: Boolean) {
        if (!rootClosed) throw XmlPullParserException("Unexpected end of DOCX XML.")
    }

    private fun checkXmlDepth(parser: XmlPullParser) {
        if (parser.depth > MAX_XML_NESTING_DEPTH) {
            throw DocumentParseException(
                "Could not read DOCX document: XML nesting is deeper than " +
                    "$MAX_XML_NESTING_DEPTH levels.",
            )
        }
    }

    private fun zipEntryLimit() =
        ResourceLimitException("DOCX ZIP exceeds maximum entry count ($MAX_ZIP_ENTRIES).")

    private fun readZipUInt16(data: ByteArray, offset: Int): Int =
        (data[offset].toInt() and 0xff) or ((data[offset + 1].toInt() and 0xff) shl 8)

    private fun readZipUInt32(data: ByteArray, offset: Int): Long =
        (readZipUInt16(data, offset).toLong()) or
            (readZipUInt16(data, offset + 2).toLong() shl 16)

    private fun readZipUInt64(data: ByteArray, offset: Int): Long {
        val high = readZipUInt32(data, offset + 4)
        return if (high == 0L) readZipUInt32(data, offset) else Long.MAX_VALUE
    }

    private fun readEntry(
        zip: ZipInputStream,
        maximumBytes: Long?,
        maximumTotalBytes: Long? = null,
        totalBeforeEntry: Long = 0,
        retain: Boolean = true,
        expectedBytes: Long,
    ): Pair<ByteArray, Long> {
        val output = if (retain) ByteArrayOutputStream() else null
        val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
        var total = 0L
        while (true) {
            val count = zip.read(buffer)
            if (count < 0) break
            val nextTotal = total + count
            if (nextTotal > expectedBytes) {
                throw DocumentParseException("Could not read DOCX document: inconsistent ZIP entry size.")
            }
            if (maximumBytes != null && nextTotal > maximumBytes) {
                throw ResourceLimitException(
                    "DOCX input exceeds configured maxDecompressedBytes ($maximumBytes).",
                )
            }
            if (
                maximumTotalBytes != null &&
                nextTotal > maximumTotalBytes - totalBeforeEntry
            ) {
                throw ResourceLimitException(
                    "DOCX input exceeds configured maxTotalDecompressedBytes ($maximumTotalBytes).",
                )
            }
            total = nextTotal
            output?.write(buffer, 0, count)
        }
        if (total != expectedBytes) {
            throw DocumentParseException("Could not read DOCX document: inconsistent ZIP entry size.")
        }
        return (output?.toByteArray() ?: ByteArray(0)) to total
    }

    private fun renderDocx(document: List<DocumentBlock>, style: DocumentStyle): ByteArray {
        document.forEach { validateXmlText(it.text) }
        val output = ByteArrayOutputStream()
        val orderedNumbering = orderedNumbering(document)
        ZipOutputStream(output).use { zip ->
            zipEntry(zip, "[Content_Types].xml", contentTypesXml)
            zipEntry(zip, "_rels/.rels", rootRelationshipsXml)
            zipEntry(zip, "word/document.xml", documentXml(document, style, orderedNumbering.first))
            zipEntry(zip, "word/styles.xml", stylesXml(style))
            zipEntry(zip, "word/numbering.xml", numberingXml(orderedNumbering.second))
            zipEntry(zip, "word/_rels/document.xml.rels", documentRelationshipsXml)
        }
        return output.toByteArray()
    }

    private fun validateXmlText(text: String) {
        var offset = 0
        while (offset < text.length) {
            val codePoint = text.codePointAt(offset)
            if (codePoint !in 0x20..0xD7FF && codePoint !in 0xE000..0xFFFD &&
                codePoint !in 0x10000..0x10FFFF &&
                codePoint != 0x09 && codePoint != 0x0A && codePoint != 0x0D
            ) {
                throw DocumentParseException(
                    "Cannot write DOCX document: invalid XML character " +
                        "U+${codePoint.toString(16).uppercase(Locale.ROOT).padStart(4, '0')}.",
                )
            }
            offset += Character.charCount(codePoint)
        }
    }

    private fun orderedNumbering(document: List<DocumentBlock>): Pair<List<Int?>, List<Int>> {
        val ids = mutableListOf<Int?>()
        val starts = mutableListOf<Int>()
        var nextId = 2
        var currentId: Int? = null
        var currentGroup: String? = null
        var inOrderedList = false
        for (block in document) {
            if (block.kind == "ordered_item") {
                if (!inOrderedList || currentGroup != block.listGroup) {
                    currentId = nextId++
                    starts += block.listStart ?: 1
                    currentGroup = block.listGroup
                }
                inOrderedList = true
                ids += currentId
            } else {
                inOrderedList = false
                currentId = null
                currentGroup = null
                ids += null
            }
        }
        return ids to starts
    }

    private fun documentXml(
        document: List<DocumentBlock>,
        style: DocumentStyle,
        orderedNumberIds: List<Int?>,
    ): String {
        val paragraphs = document.mapIndexed { index, block ->
            val properties = when {
                block.kind.startsWith("heading") ->
                    "<w:pPr><w:pStyle w:val=\"Heading${block.kind.removePrefix("heading")}\"/></w:pPr>"
                block.kind == "list_item" || block.kind == "ordered_item" -> {
                    val numId = if (block.kind == "ordered_item") orderedNumberIds[index] ?: 2 else 1
                    "<w:pPr><w:numPr><w:ilvl w:val=\"0\"/><w:numId w:val=\"$numId\"/>" +
                        "</w:numPr></w:pPr>"
                }
                else -> ""
            }
            val runs = strongSpans(block.text).joinToString("") { span ->
                val runStyle = if (span.strong) {
                    """<w:rPr><w:b/><w:color w:val="${style.colors.accent.removePrefix("#").uppercase(Locale.ROOT)}"/></w:rPr>"""
                } else ""
                """<w:r>$runStyle<w:t xml:space="preserve">${xmlEscape(span.text)}</w:t></w:r>"""
            }
            "<w:p>$properties$runs</w:p>"
        }.joinToString("")
        val background = if (style.colors.background.equals("#ffffff", ignoreCase = true)) "" else
            """<w:background w:color="${style.colors.background.removePrefix("#").uppercase(Locale.ROOT)}"/>"""
        return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="$WORD_NAMESPACE">$background<w:body>$paragraphs
<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080"/></w:sectPr>
</w:body></w:document>"""
    }

    private fun stylesXml(style: DocumentStyle): String {
        val template = style.template
        val normalColor = style.colors.text.removePrefix("#")
        val headingColor = style.colors.heading.removePrefix("#")
        val headings = (1..6).joinToString("") { level ->
            val size = max(template.headingSizePt - 2f * (level - 1), template.fontSizePt)
            """<w:style w:type="paragraph" w:styleId="Heading$level"><w:name w:val="Heading $level"/>
<w:rPr><w:rFonts w:ascii="${xmlEscape(template.fontFamily)}" w:hAnsi="${xmlEscape(template.fontFamily)}"/>
<w:b/><w:color w:val="$headingColor"/><w:sz w:val="${(size * 2).roundToInt()}"/></w:rPr></w:style>"""
        }
        return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="$WORD_NAMESPACE">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="${xmlEscape(template.fontFamily)}" w:hAnsi="${xmlEscape(template.fontFamily)}"/>
<w:color w:val="$normalColor"/><w:sz w:val="${(template.fontSizePt * 2).roundToInt()}"/></w:rPr></w:rPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
$headings
</w:styles>"""
    }

    private fun zipEntry(zip: ZipOutputStream, name: String, content: String) {
        zip.putNextEntry(ZipEntry(name))
        zip.write(content.toByteArray(Charsets.UTF_8))
        zip.closeEntry()
    }

    // FontBox's file-backed reader recurses on API 23. Initialize the cached
    // standard fonts once using PDFBox's bundled fallback instead.
    private val api23StandardFonts = lazy {
        val previous = PDFBoxConfig.getFontLoadLevel()
        try {
            PDFBoxConfig.setFontLoadLevel(PDFBoxConfig.FontLoadLevel.NONE)
            PDType1Font.HELVETICA
        } finally {
            PDFBoxConfig.setFontLoadLevel(previous)
        }
    }

    private fun initializePdfBox(context: Context) {
        PDFBoxResourceLoader.init(context.applicationContext)
        if (Build.VERSION.SDK_INT == Build.VERSION_CODES.M) api23StandardFonts.value
    }

    private fun parsePdf(
        context: Context,
        data: ByteArray,
        limits: ResourceLimits?,
    ): List<DocumentBlock> {
        initializePdfBox(context)
        try {
            PDDocument.load(ByteArrayInputStream(data)).use { pdf ->
                if (pdf.isEncrypted) {
                    throw DocumentParseException(
                        "Could not read PDF document: encrypted PDFs are not supported.",
                    )
                }
                val maximumPages = limits?.maxPdfPages
                if (maximumPages != null && pdf.numberOfPages > maximumPages) {
                    throw ResourceLimitException(
                        "PDF contains ${pdf.numberOfPages} pages; configured maxPdfPages is " +
                            "$maximumPages.",
                    )
                }
                val maximumChars = limits?.maxTextChars
                val text = if (maximumChars == null) {
                    PDFTextStripper().getText(pdf)
                } else {
                    val writer = LimitedWriter(maximumChars.toLong())
                    PDFTextStripper().writeText(pdf, writer)
                    writer.toString()
                }
                return parseMarkdown(text)
            }
        } catch (error: IOException) {
            throw DocumentParseException("Could not read PDF document: ${error.message}", error)
        }
    }

    private fun checkTextSize(size: Long, suffix: String, limits: ResourceLimits?) {
        val maximum = limits?.maxTextChars ?: return
        if (size > maximum) {
            throw ResourceLimitException(
                "${suffix.uppercase(Locale.ROOT)} input extracts more than the configured " +
                    "maxTextChars ($maximum).",
            )
        }
    }

    private class LimitedWriter(private val maximumChars: Long) : Writer() {
        private val contents = StringBuilder()
        private var characterCount = 0L
        private var previousWasHighSurrogate = false

        override fun write(buffer: CharArray, offset: Int, length: Int) {
            var additionalCharacters = 0L
            var lastWasHighSurrogate = previousWasHighSurrogate
            for (index in offset until offset + length) {
                val character = buffer[index]
                if (!lastWasHighSurrogate || !Character.isLowSurrogate(character)) {
                    additionalCharacters++
                }
                lastWasHighSurrogate = Character.isHighSurrogate(character)
            }
            if (characterCount + additionalCharacters > maximumChars) {
                throw ResourceLimitException(
                    "PDF input extracts more than the configured maxTextChars ($maximumChars).",
                )
            }
            contents.append(buffer, offset, length)
            characterCount += additionalCharacters
            previousWasHighSurrogate = lastWasHighSurrogate
        }

        override fun flush() = Unit

        override fun close() = Unit

        override fun toString(): String = contents.toString()
    }

    private fun renderPdf(context: Context, document: List<DocumentBlock>, style: DocumentStyle): ByteArray {
        initializePdfBox(context)
        val output = ByteArrayOutputStream()
        PDDocument().use { pdf ->
            var page = PDPage(PDRectangle.LETTER)
            pdf.addPage(page)
            var stream = PDPageContentStream(pdf, page)
            var y = page.mediaBox.height - 54f
            var orderedNumber = 0
            var orderedGroup: String? = null

            fun drawBackground() {
                if (!style.colors.background.equals("#ffffff", ignoreCase = true)) {
                    val rgb = style.colors.background.removePrefix("#").chunked(2).map { it.toInt(16) / 255f }
                    stream.saveGraphicsState()
                    stream.setNonStrokingColor(PDColor(rgb.toFloatArray(), PDDeviceRGB.INSTANCE))
                    stream.addRect(0f, 0f, page.mediaBox.width, page.mediaBox.height)
                    stream.fill()
                    stream.restoreGraphicsState()
                }
            }
            drawBackground()

            fun nextPage() {
                stream.close()
                page = PDPage(PDRectangle.LETTER)
                pdf.addPage(page)
                stream = PDPageContentStream(pdf, page)
                y = page.mediaBox.height - 54f
                drawBackground()
            }

            for (block in document) {
                val isHeading = block.kind.startsWith("heading")
                val font = when {
                    isHeading && style.template.fontFamily.contains("times", ignoreCase = true) ->
                        PDType1Font.TIMES_BOLD
                    isHeading -> PDType1Font.HELVETICA_BOLD
                    style.template.fontFamily.contains("times", ignoreCase = true) ->
                        PDType1Font.TIMES_ROMAN
                    else -> PDType1Font.HELVETICA
                }
                val size = if (isHeading) {
                    val level = block.kind.removePrefix("heading").toInt()
                    max(style.template.headingSizePt - 2f * (level - 1), style.template.fontSizePt)
                } else {
                    style.template.fontSizePt
                }
                val color = if (isHeading) style.colors.heading else style.colors.text
                fun pdfColor(hex: String) = PDColor(
                    hex.removePrefix("#").chunked(2).map { it.toInt(16) / 255f }.toFloatArray(),
                    PDDeviceRGB.INSTANCE,
                )
                val normalColor = pdfColor(color)
                val accentColor = pdfColor(style.colors.accent)
                val boldFont = if (style.template.fontFamily.contains("times", ignoreCase = true)) {
                    PDType1Font.TIMES_BOLD
                } else {
                    PDType1Font.HELVETICA_BOLD
                }
                val prefix = when (block.kind) {
                    "list_item" -> {
                        orderedNumber = 0
                        orderedGroup = null
                        "- "
                    }
                    "ordered_item" -> {
                        if (orderedGroup != block.listGroup) {
                            orderedNumber = (block.listStart ?: 1) - 1
                            orderedGroup = block.listGroup
                        }
                        "${++orderedNumber}. "
                    }
                    else -> {
                        orderedNumber = 0
                        orderedGroup = null
                        ""
                    }
                }
                val pdfText = replaceUnsupportedPdfCharacters(prefix + block.text, font)
                val spans = strongSpans(pdfText)
                val lines = if (spans.any { it.strong }) {
                    wrapStyledText(spans, font, boldFont, size, page.mediaBox.width - 108f)
                } else {
                    wrapText(pdfText, font, size, page.mediaBox.width - 108f)
                        .map { listOf(InlineSpan(it, false)) }
                }
                for (line in lines) {
                    val lineHeight = size * 1.4f
                    if (y - lineHeight < 54f) nextPage()
                    stream.beginText()
                    stream.newLineAtOffset(54f, y)
                    for (span in line) {
                        stream.setFont(if (span.strong) boldFont else font, size)
                        stream.setNonStrokingColor(if (span.strong) accentColor else normalColor)
                        stream.showText(span.text)
                    }
                    stream.endText()
                    y -= lineHeight
                }
                y -= if (isHeading) 6f else 3f
            }
            stream.close()
            pdf.save(output)
        }
        return output.toByteArray()
    }

    private data class InlineSpan(val text: String, val strong: Boolean)

    private fun replaceUnsupportedPdfCharacters(text: String, font: PDType1Font): String {
        val result = StringBuilder(text.length)
        var index = 0
        while (index < text.length) {
            val codePoint = text.codePointAt(index)
            val character = String(Character.toChars(codePoint))
            result.append(
                try {
                    // Explicit breaks are layout instructions, not font glyphs.
                    if (codePoint != '\n'.code) font.getStringWidth(character)
                    character
                } catch (_: IllegalArgumentException) {
                    "?"
                },
            )
            index += Character.charCount(codePoint)
        }
        return result.toString()
    }

    private fun strongSpans(text: String): List<InlineSpan> {
        val spans = mutableListOf<InlineSpan>()
        var position = 0
        while (position < text.length) {
            val start = text.indexOf("**", position)
            if (start < 0) {
                spans += InlineSpan(text.substring(position), false)
                break
            }
            val end = text.indexOf("**", start + 3)
            val newline = text.substring(start + 2, if (end < 0) text.length else end).indexOf('\n')
            if (newline >= 0) {
                val next = start + 3 + newline
                spans += InlineSpan(text.substring(position, next), false)
                position = next
            } else if (end < 0) {
                spans += InlineSpan(text.substring(position), false)
                break
            } else {
                if (start > position) spans += InlineSpan(text.substring(position, start), false)
                spans += InlineSpan(text.substring(start + 2, end), true)
                position = end + 2
            }
        }
        return spans
    }

    private fun wrapStyledText(
        spans: List<InlineSpan>,
        normal: PDType1Font,
        bold: PDType1Font,
        size: Float,
        maxWidth: Float,
    ): List<List<InlineSpan>> {
        val lines = mutableListOf<List<InlineSpan>>()
        var line = mutableListOf<InlineSpan>()
        var width = 0f
        var wrappedLineStart = false
        var lineHasWhitespace = false
        var tokenLength = 0

        fun appendText(text: String, strong: Boolean) {
            if (text.isEmpty()) return
            val last = line.lastOrNull()
            if (last != null && last.strong == strong) {
                line[line.lastIndex] = InlineSpan(last.text + text, strong)
            } else {
                line += InlineSpan(text, strong)
            }
        }

        fun pushLine() {
            lines += line.ifEmpty { listOf(InlineSpan("", false)) }
            line = mutableListOf()
            width = 0f
            wrappedLineStart = false
            lineHasWhitespace = false
            tokenLength = 0
        }

        for (span in spans) {
            val font = if (span.strong) bold else normal
            for (character in span.text) {
                if (character == '\n') {
                    pushLine()
                    continue
                }
                if (wrappedLineStart && character == ' ') {
                    continue
                }
                val chunk = character.toString()
                val chunkWidth = font.getStringWidth(chunk) * size / 1000f
                if (line.isNotEmpty() && width + chunkWidth > maxWidth) {
                    val allowShortTokenOverflow = !lineHasWhitespace && tokenLength in 1..31 && character != ' '
                    if (!allowShortTokenOverflow) {
                        pushLine()
                        wrappedLineStart = true
                        if (character == ' ') {
                            continue
                        }
                    }
                }
                appendText(chunk, span.strong)
                width += chunkWidth
                if (character == ' ') {
                    lineHasWhitespace = true
                    tokenLength = 0
                } else {
                    tokenLength += 1
                    wrappedLineStart = false
                }
            }
        }
        if (line.isNotEmpty()) {
            lines += line
        } else if (lines.isEmpty()) {
            lines += listOf(InlineSpan("", false))
        }
        return lines
    }

    private fun wrapText(text: String, font: PDType1Font, size: Float, maxWidth: Float): List<String> {
        return wrapStyledText(listOf(InlineSpan(text, false)), font, font, size, maxWidth)
            .map { spans -> spans.joinToString(separator = "") { it.text } }
    }

    private fun xmlEscape(value: String): String = value
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\"", "&quot;")
        .replace("'", "&apos;")

    private val contentTypesXml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
</Types>"""

    private val rootRelationshipsXml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

    private val documentRelationshipsXml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>"""

    private fun numberingXml(orderedListStarts: List<Int>): String {
        val orderedNumbers = orderedListStarts.mapIndexed { index, start ->
            """<w:num w:numId="${index + 2}"><w:abstractNumId w:val="1"/>""" +
                """<w:lvlOverride w:ilvl="0"><w:startOverride w:val="$start"/></w:lvlOverride></w:num>"""
        }.joinToString("")
        return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="$WORD_NAMESPACE">
<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl></w:abstractNum>
<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>
<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>$orderedNumbers
</w:numbering>"""
    }
}
