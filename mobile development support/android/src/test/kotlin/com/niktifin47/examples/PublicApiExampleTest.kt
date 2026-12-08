package com.niktifin47.examples

import com.niktifin47.apiformatfix.ApiFormatFix
import com.niktifin47.apiformatfix.ResourceLimitException
import com.niktifin47.apiformatfix.ResourceLimits
import org.junit.Test

class PublicApiExampleTest {
    @Test
    fun convertMarkdownToHtml() {
        val source = "# Project update\n\n**Ready to share.**"
        val capabilities = ApiFormatFix.getFormatCapabilities()
        check(capabilities[".md"]?.canRead == true && capabilities[".html"]?.canWrite == true)

        val html: String = ApiFormatFix.formatText(
            source, "md", "html",
            preset = "friendly",
            resourceLimits = ResourceLimits(maxInputBytes = 1024),
        )
        check("<strong>Ready to share.</strong>" in html)

        try {
            ApiFormatFix.formatText(
                source, "md", "html", resourceLimits = ResourceLimits(maxInputBytes = 4),
            )
            error("Expected the input limit to reject the conversion.")
        } catch (_: ResourceLimitException) {
            println("Rejected content that exceeded the input limit.")
        }

        println(html)
    }
}
