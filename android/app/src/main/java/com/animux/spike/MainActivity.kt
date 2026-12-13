package com.animux.spike

import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlin.concurrent.thread

class MainActivity : ComponentActivity() {
    private var status by mutableStateOf("Cargando Python…")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { Text(status) }
        val started = System.currentTimeMillis()
        thread(name = "animux-py") {
            if (!Python.isStarted()) Python.start(AndroidPlatform(this))
            val api = Python.getInstance().getModule("mobile_api")
            val reply = api.callAttr("search", "frieren", "es", false).toString()
            Log.i(TAG, "PY ready ms=${System.currentTimeMillis() - started}")
            Log.i(TAG, "search: ${reply.take(300)}")
            runOnUiThread { status = reply.take(300) }
        }
    }

    companion object { const val TAG = "AnimuxSpike" }
}
