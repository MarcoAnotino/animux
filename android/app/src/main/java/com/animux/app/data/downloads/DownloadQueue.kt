package com.animux.app.data.downloads

import com.animux.app.data.Mode
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException

/** A pending episode. [title] is the series title shown in the UI; [failed] entries wait for a manual retry. */
data class QueueEntry(val key: DownloadKey, val title: String, val attempts: Int = 0, val failed: Boolean = false)

/**
 * Episodes waiting to be resolved and downloaded, in order. Persisted to [file] after every change
 * (temp file + rename) so a killed app resumes where it was; an unreadable file starts empty.
 * Thread-safe: the worker and the UI both touch it.
 */
class DownloadQueue(private val file: File) {
    private val lock = Any()
    private var items: List<QueueEntry> = read()

    fun entries(): List<QueueEntry> = synchronized(lock) { items }

    /** Adds keys not already queued, up to [DownloadRules.MAX_QUEUE] entries; returns how many it added. */
    fun add(keys: List<DownloadKey>, titles: Map<String, String>): Int = synchronized(lock) {
        val seen = items.mapTo(HashSet()) { it.key.id }
        val added = mutableListOf<QueueEntry>()
        for (key in keys) {
            if (items.size + added.size >= DownloadRules.MAX_QUEUE) break
            if (!seen.add(key.id)) continue
            added += QueueEntry(key, titles[key.seriesId].orEmpty())
        }
        if (added.isNotEmpty()) save(items + added)
        added.size
    }

    fun remove(id: String) = update { list -> list.filterNot { it.key.id == id } }

    fun removeSeries(seriesId: String, mode: Mode) =
        update { list -> list.filterNot { it.key.seriesId == seriesId && it.key.mode == mode } }

    fun next(): QueueEntry? = synchronized(lock) { items.firstOrNull { !it.failed } }

    fun markFailed(id: String, attempts: Int) =
        update { list -> list.map { if (it.key.id == id) it.copy(failed = true, attempts = attempts) else it } }

    fun retry(id: String) =
        update { list -> list.map { if (it.key.id == id) it.copy(failed = false, attempts = 0) else it } }

    private fun update(change: (List<QueueEntry>) -> List<QueueEntry>) = synchronized(lock) {
        val next = change(items)
        if (next != items) save(next)
    }

    private fun save(next: List<QueueEntry>) {
        items = next
        val array = JSONArray()
        next.forEach {
            array.put(
                JSONObject().put("id", it.key.id).put("title", it.title)
                    .put("attempts", it.attempts).put("failed", it.failed),
            )
        }
        try {
            file.parentFile?.mkdirs()
            val tmp = File(file.parentFile, "${file.name}.tmp")
            tmp.writeText(array.toString())
            if (!tmp.renameTo(file)) throw IOException("rename failed")
        } catch (_: IOException) {
            // The in-memory queue still works this session; the next successful save persists it.
        }
    }

    private fun read(): List<QueueEntry> = try {
        val array = JSONArray(file.readText())
        (0 until array.length()).mapNotNull { i ->
            val o = array.optJSONObject(i) ?: return@mapNotNull null
            val key = DownloadKey.parse(o.optString("id")) ?: return@mapNotNull null
            QueueEntry(key, o.optString("title"), o.optInt("attempts", 0), o.optBoolean("failed", false))
        }.distinctBy { it.key.id }.take(DownloadRules.MAX_QUEUE)
    } catch (_: IOException) {
        emptyList()
    } catch (_: JSONException) {
        emptyList()
    }
}
