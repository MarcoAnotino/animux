package com.animux.spike

import android.os.Bundle
import android.util.Log
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.media3.ui.PlayerView
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONObject
import kotlin.concurrent.thread

class MainActivity : ComponentActivity() {
    private val lines = mutableStateListOf<String>()
    private var spikePlayer by mutableStateOf<SpikePlayer?>(null)
    private var running by mutableStateOf(false)
    private var api: PyObject? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            Column(Modifier.fillMaxSize().background(Color(0xFF131118)).padding(16.dp)) {
                spikePlayer?.let { sp ->
                    AndroidView(
                        factory = { PlayerView(it).apply { player = sp.player; keepScreenOn = true } },
                        modifier = Modifier.fillMaxWidth().aspectRatio(16f / 9f),
                    )
                }
                Button(onClick = { runChecks() }, enabled = !running) { Text("Ejecutar pruebas") }
                lines.forEach {
                    Text(it, color = Color(0xFFECE8F2), fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                }
            }
        }
        if (intent.getBooleanExtra("autorun", false)) runChecks()
    }

    private fun pythonApi(): PyObject {
        api?.let { return it }
        val started = System.currentTimeMillis()
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
        val module = Python.getInstance().getModule("mobile_api")
        Log.i(TAG, "PY ready ms=${System.currentTimeMillis() - started}")
        api = module
        return module
    }

    private fun runChecks() {
        running = true
        lines.clear()
        lines += "$ animux spike — pruebas de la fase 0"
        thread(name = "animux-checks") {
            val py = pythonApi()
            val results = SpikeChecks.run(py) { result ->
                runOnUiThread {
                    lines += "${if (result.ok) "✓" else "✗"} ${result.name} ${result.millis} ms  ${result.detail.take(90)}"
                }
            }
            val wanted = intent.getStringExtra("play") ?: "en-sub"
            val stream = results.firstOrNull { it.name == wanted && it.ok }?.stream
                ?: results.firstOrNull { it.ok && it.stream != null }?.stream
            if (stream != null) play(py, stream)
            runOnUiThread { running = false }
        }
    }

    /** Runs on a background thread: Python calls never touch the main thread. */
    private fun play(py: PyObject, stream: JSONObject) {
        val url = stream.getString("url")
        val isHls = stream.optString("ext").contains("m3u8") || url.substringBefore('?').endsWith(".m3u8")
        if (!isHls) {
            // Direct files (MP4 from mp4upload) play as-is with their Referer.
            Log.i(TAG, "DIRECT extractor=${stream.optString("extractor")} ext=${stream.optString("ext")}")
            runOnUiThread {
                window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                spikePlayer?.release()
                spikePlayer = SpikePlayer(this, url, stream, hls = false, startMs = intent.getLongExtra("start_ms", 0L))
            }
            return
        }
        val reply = JSONObject(
            py.callAttr("proxy_start", stream.getString("url"), stream.optString("referer"), stream.optString("origin")).toString()
        )
        if (!reply.getBoolean("ok")) {
            Log.e(TAG, "PLAYER error=proxy ${reply.optString("error")}")
            return
        }
        val localUrl = reply.getString("url")
        Log.i(TAG, "PROXY url=$localUrl extractor=${stream.optString("extractor")}")
        var subtitlePath = ""
        var subtitleMime = ""
        val subtitleUrl = stream.optString("subtitle_url")
        if (subtitleUrl.isNotEmpty()) {
            val sub = JSONObject(
                py.callAttr("subtitle", subtitleUrl, stream.optString("referer"), stream.optString("origin"), cacheDir.absolutePath).toString()
            )
            if (sub.getBoolean("ok")) {
                subtitlePath = sub.getString("path")
                subtitleMime = sub.getString("mime")
            }
            Log.i(TAG, "SUBTITLE ok=${sub.getBoolean("ok")} mime=$subtitleMime error=${sub.optString("error")}")
        }
        runOnUiThread {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            spikePlayer?.release()
            spikePlayer = SpikePlayer(
                this, localUrl, stream, subtitlePath, subtitleMime,
                startMs = intent.getLongExtra("start_ms", 0L),
            )
        }
    }

    override fun onStop() {
        super.onStop()
        spikePlayer?.release()
        spikePlayer = null
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        api?.let { py -> thread(name = "animux-proxy-stop") { py.callAttr("proxy_stop") } }
    }

    companion object { const val TAG = "AnimuxSpike" }
}
