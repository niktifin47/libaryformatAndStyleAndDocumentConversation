package com.niktifin47.consumer.aar;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import android.content.Context;

import com.niktifin47.apiformatfix.ApiFormatFix;
import com.niktifin47.apiformatfix.InvalidOptionException;
import com.niktifin47.apiformatfix.ResourceLimitException;
import com.niktifin47.apiformatfix.ResourceLimits;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.nio.charset.StandardCharsets;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = {35})
public class AarJavaConsumerTest {
    @Test
    public void consumesCompiledAarFromJava() {
        Context context = RuntimeEnvironment.getApplication();
        String html = ApiFormatFix.formatText(
            "# Java", "md", "html", "formal", null,
            new ResourceLimits(64L, null, null, null, null), false
        );
        assertTrue(html.contains("<h1>Java</h1>"));
        assertTrue(ApiFormatFix.getFormatCapabilities().get(".docx").getCanWrite());

        byte[] docx = ApiFormatFix.formatContent(
            context, "# Java".getBytes(StandardCharsets.UTF_8), "md", "docx",
            "formal", null, null, false
        );
        assertEquals(
            "# Java\n",
            new String(
                ApiFormatFix.formatContent(
                    context, docx, "docx", "md", "formal", null, null, false
                ),
                StandardCharsets.UTF_8
            )
        );
        assertThrows(
            InvalidOptionException.class,
            () -> new ResourceLimits(0L, null, null, null, null)
        );
        assertThrows(
            ResourceLimitException.class,
            () -> ApiFormatFix.formatText(
                "too long", "md", "html", "formal", null,
                new ResourceLimits(3L, null, null, null, null), false
            )
        );
    }
}
