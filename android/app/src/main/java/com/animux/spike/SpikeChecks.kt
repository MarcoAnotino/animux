package com.animux.spike

import android.util.Log
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import org.json.JSONObject

data class CheckResult(
    val name: String,
    val ok: Boolean,
    val millis: Long,
    val detail: String,
    val stream: JSONObject? = null,
)

/** Phase 0 checks from the design doc, run in order on a background thread. */
object SpikeChecks {
    private const val TAG = MainActivity.TAG

    fun run(api: PyObject, onResult: (CheckResult) -> Unit): List<CheckResult> {
        val results = listOf(
            { resolve(api, "es-sub", "es", false, "jkanime:") },
            { resolve(api, "es-dub", "es", true, "") },
            { resolve(api, "en-sub", "en", false, "miruro:") },
            { resolve(api, "en-dub", "en", true, "miruro:") },
            { aniZone() },
        ).map { check ->
            val result = check()
            Log.i(TAG, "CHECK ${result.name} ok=${result.ok} ms=${result.millis} ${result.detail}")
            onResult(result)
            result
        }
        return results
    }

    private fun resolve(api: PyObject, name: String, lang: String, dub: Boolean, prefix: String): CheckResult {
        val started = System.currentTimeMillis()
        fun done(ok: Boolean, detail: String, stream: JSONObject? = null) =
            CheckResult(name, ok, System.currentTimeMillis() - started, detail, stream)
        return try {
            val search = JSONObject(api.callAttr("search", "frieren", lang, dub).toString())
            if (!search.getBoolean("ok")) return done(false, "search error=${search.optString("error")}")
            val items = search.getJSONArray("items")
            val item = (0 until items.length()).map { items.getJSONObject(it) }
                .firstOrNull { it.getString("id").startsWith(prefix) }
                ?: return done(false, "no ${prefix.ifEmpty { "any" }} item in ${items.length()} results")
            val reply = JSONObject(
                api.callAttr("episode", item.getString("id"), "1", lang, dub, item.getString("title")).toString()
            )
            if (!reply.getBoolean("ok")) return done(false, "episode error=${reply.optString("error")}")
            val stream = reply.getJSONObject("result")
            val extractor = stream.optString("extractor")
            done(
                prefix.isEmpty() || extractor == prefix.removeSuffix(":"),
                "extractor=$extractor audio=${stream.optString("audio_lang")} " +
                    "sub=${stream.optString("subtitle_url").isNotEmpty()} origin=${stream.optString("origin")}",
                stream,
            )
        } catch (exc: Exception) {
            done(false, "exception=${exc.message}")
        }
    }

    /** AniZone on Android has no curl-cffi; report what its urllib path does. */
    private fun aniZone(): CheckResult {
        val started = System.currentTimeMillis()
        fun done(ok: Boolean, detail: String) =
            CheckResult("anizone", ok, System.currentTimeMillis() - started, detail)
        return try {
            val extractor = Python.getInstance().getModule("extractors.anizone").callAttr("AniZoneExtractor")
            val items = extractor.callAttr("search", "Frieren").asList()
            if (items.isEmpty()) return done(false, "search returned no results")
            val id = items[0].asMap()[PyObject.fromJava("id")].toString()
            val result = extractor.callAttr("get_episode", id, "1").asMap()
            done(true, "id=$id url=${result[PyObject.fromJava("url")].toString().take(40)}")
        } catch (exc: Exception) {
            done(false, "exception=${exc.message?.lineSequence()?.firstOrNull()}")
        }
    }
}
