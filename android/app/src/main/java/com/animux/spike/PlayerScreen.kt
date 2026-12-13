package com.animux.spike

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import org.json.JSONObject

/** Builds and watches the spike's ExoPlayer for one resolved stream. */
class SpikePlayer(
    context: Context,
    localUrl: String,
    stream: JSONObject,
    subtitlePath: String = "",
    subtitleMime: String = "",
    startMs: Long = 0,
    hls: Boolean = true,
) {
    private val handler = Handler(Looper.getMainLooper())
    private var rebuffers = 0
    private var wasReady = false

    val player: ExoPlayer

    init {
        val headers = buildMap {
            stream.optString("referer").takeIf { it.isNotEmpty() }?.let { put("Referer", it) }
            stream.optString("origin").takeIf { it.isNotEmpty() }?.let { put("Origin", it) }
        }
        // The proxy (127.0.0.1) needs no headers; the side-loaded subtitle host may.
        val http = DefaultHttpDataSource.Factory()
            .setAllowCrossProtocolRedirects(true)
            .setDefaultRequestProperties(headers)
        val loadControl = DefaultLoadControl.Builder()
            .setBufferDurationsMs(50_000, 300_000, 2_500, 5_000)
            .setTargetBufferBytes(256 * 1024 * 1024)
            .setPrioritizeTimeOverSizeThresholds(true)
            .build()
        player = ExoPlayer.Builder(context)
            .setLoadControl(loadControl)
            // DefaultDataSource reads file:// (the downloaded subtitle) and
            // delegates http(s) to the factory with the stream headers.
            .setMediaSourceFactory(DefaultMediaSourceFactory(DefaultDataSource.Factory(context, http)))
            .build()
        val audio = stream.optString("audio_lang")
        player.trackSelectionParameters = player.trackSelectionParameters.buildUpon()
            .apply { if (audio.isNotEmpty()) setPreferredAudioLanguage(audio) }
            .setPreferredTextLanguage("en")
            .build()

        val item = MediaItem.Builder().setUri(localUrl)
        if (hls) item.setMimeType(MimeTypes.APPLICATION_M3U8)
        // Python downloaded the subtitle with the stream's headers and read
        // its real format (Miruro labels ASS files as "vtt").
        if (subtitlePath.isNotEmpty()) {
            item.setSubtitleConfigurations(
                listOf(
                    MediaItem.SubtitleConfiguration.Builder(Uri.fromFile(java.io.File(subtitlePath)))
                        .setMimeType(subtitleMime)
                        .setLanguage("en")
                        .setSelectionFlags(C.SELECTION_FLAG_DEFAULT)
                        .build()
                )
            )
        }
        player.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(state: Int) {
                if (state == Player.STATE_READY) wasReady = true
                if (state == Player.STATE_BUFFERING && wasReady) rebuffers++
                log()
            }

            override fun onTracksChanged(tracks: androidx.media3.common.Tracks) {
                tracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }.forEach { group ->
                    for (i in 0 until group.length) {
                        val f = group.getTrackFormat(i)
                        Log.i(
                            MainActivity.TAG,
                            "TEXT track id=${f.id} mime=${f.sampleMimeType} codecs=${f.codecs} lang=${f.language} " +
                                "selected=${group.isTrackSelected(i)} supported=${group.isTrackSupported(i)}",
                        )
                    }
                }
            }

            override fun onCues(cueGroup: androidx.media3.common.text.CueGroup) {
                val text = cueGroup.cues.joinToString(" | ") { it.text?.toString().orEmpty() }
                if (text.isNotBlank()) Log.i(MainActivity.TAG, "CUES n=${cueGroup.cues.size} text=${text.take(60)}")
            }

            override fun onPlayerError(error: PlaybackException) {
                Log.e(MainActivity.TAG, "PLAYER error=${error.errorCodeName} ${error.message}")
            }
        })
        player.addAnalyticsListener(object : androidx.media3.exoplayer.analytics.AnalyticsListener {
            override fun onLoadError(
                eventTime: androidx.media3.exoplayer.analytics.AnalyticsListener.EventTime,
                loadEventInfo: androidx.media3.exoplayer.source.LoadEventInfo,
                mediaLoadData: androidx.media3.exoplayer.source.MediaLoadData,
                error: java.io.IOException,
                wasCanceled: Boolean,
            ) {
                Log.e(MainActivity.TAG, "LOAD error uri=${loadEventInfo.uri.scheme} type=${mediaLoadData.dataType} ${error.javaClass.simpleName}: ${error.message}")
            }
        })
        player.setMediaItem(item.build(), startMs)
        player.prepare()
        player.playWhenReady = true
        handler.post(object : Runnable {
            override fun run() {
                log()
                handler.postDelayed(this, 5_000)
            }
        })
    }

    private fun log() {
        val state = when (player.playbackState) {
            Player.STATE_READY -> "READY"
            Player.STATE_BUFFERING -> "BUFFERING"
            Player.STATE_ENDED -> "ENDED"
            else -> "IDLE"
        }
        val texts = player.currentTracks.groups.count { it.type == C.TRACK_TYPE_TEXT && it.isSelected }
        val audio = player.currentTracks.groups.firstOrNull { it.type == C.TRACK_TYPE_AUDIO && it.isSelected }
            ?.getTrackFormat(0)?.language
        Log.i(
            MainActivity.TAG,
            "PLAYER state=$state pos=${player.currentPosition} buffered=${player.bufferedPosition} " +
                "rebuffers=$rebuffers audio=$audio text_selected=$texts",
        )
    }

    fun release() {
        handler.removeCallbacksAndMessages(null)
        player.release()
    }
}
