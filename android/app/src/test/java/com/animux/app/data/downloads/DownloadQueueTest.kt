package com.animux.app.data.downloads

import com.animux.app.data.Mode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class DownloadQueueTest {
    @get:Rule val tmp = TemporaryFolder()

    private fun file() = File(tmp.root, "downloads/queue.json")
    private fun key(ep: Int, series: String = "s", mode: Mode = Mode.SUB_ES) = DownloadKey(series, mode, ep.toString())

    @Test fun addSkipsDuplicatesAndCapsAt300() {
        val q = DownloadQueue(file())
        assertEquals(300, q.add((1..301).map { key(it) }, mapOf("s" to "Show")))
        assertEquals(300, q.entries().size)
        assertEquals(0, q.add(listOf(key(1)), emptyMap()))
        assertEquals("Show", q.entries().first().title)
    }

    @Test fun addInsideOneCallSkipsDuplicatesToo() {
        val q = DownloadQueue(file())
        assertEquals(1, q.add(listOf(key(1), key(1)), emptyMap()))
    }

    @Test fun persistsAcrossInstances() {
        DownloadQueue(file()).add(listOf(key(1), key(2)), mapOf("s" to "Show"))
        val again = DownloadQueue(file())
        assertEquals(listOf("1", "2"), again.entries().map { it.key.episode })
        assertEquals("Show", again.entries()[0].title)
    }

    @Test fun corruptFileReadsAsEmpty() {
        file().parentFile!!.mkdirs()
        file().writeText("{not json")
        val q = DownloadQueue(file())
        assertTrue(q.entries().isEmpty())
        assertEquals(1, q.add(listOf(key(1)), emptyMap()))
    }

    @Test fun removeSeriesDropsOnlyThatSeriesAndMode() {
        val q = DownloadQueue(file())
        q.add(listOf(key(1), key(2), key(1, mode = Mode.DUB_ES), key(1, series = "other")), emptyMap())
        q.removeSeries("s", Mode.SUB_ES)
        assertEquals(listOf(key(1, mode = Mode.DUB_ES), key(1, series = "other")), q.entries().map { it.key })
    }

    @Test fun removeDropsOneEntry() {
        val q = DownloadQueue(file())
        q.add(listOf(key(1), key(2)), emptyMap())
        q.remove(key(1).id)
        assertEquals(listOf(key(2)), DownloadQueue(file()).entries().map { it.key })
    }

    @Test fun nextSkipsFailedEntries() {
        val q = DownloadQueue(file())
        q.add(listOf(key(1), key(2)), emptyMap())
        q.markFailed(key(1).id, attempts = 2)
        assertEquals(key(2), q.next()!!.key)
        q.markFailed(key(2).id, attempts = 2)
        assertNull(q.next())
        val failed = DownloadQueue(file()).entries().first()
        assertTrue(failed.failed)
        assertEquals(2, failed.attempts)
    }

    @Test fun retryClearsFailed() {
        val q = DownloadQueue(file())
        q.add(listOf(key(1)), emptyMap())
        q.markFailed(key(1).id, attempts = 2)
        q.retry(key(1).id)
        val entry = q.next()!!
        assertEquals(key(1), entry.key)
        assertEquals(0, entry.attempts)
    }
}
