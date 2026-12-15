package com.niktifin47.consumer.aar

import com.niktifin47.apiformatfix.ApiFormatFix
import com.niktifin47.apiformatfix.ResourceLimits
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AarKotlinConsumerTest {
    @Test
    fun consumesCompiledAarFromKotlin() {
        val context = RuntimeEnvironment.getApplication()
        assertTrue(ApiFormatFix.getFormatCapabilities().getValue(".pdf").canWrite)
        assertTrue(
            "<h1>AAR</h1>" in ApiFormatFix.formatText(
                "# AAR",
                "md",
                "html",
                resourceLimits = ResourceLimits(maxInputBytes = 64),
            ),
        )
        assertEquals(
            "# AAR\n",
            ApiFormatFix.formatContent(
                context,
                ApiFormatFix.formatContent(context, "# AAR", "md", "docx"),
                "docx",
                "md",
            ).toString(Charsets.UTF_8),
        )
    }
}
