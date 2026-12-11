package com.niktifin47.consumer

import android.app.Activity
import android.os.Bundle
import android.widget.TextView
import com.niktifin47.apiformatfix.ApiFormatFix

class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(TextView(this).apply {
            text = ApiFormatFix.formatText("# Consumer\n\nDocument conversion is available.", "md", "md")
        })
    }
}
