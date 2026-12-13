package com.animux.app.ui.player

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.util.Log
import com.animux.app.BuildConfig
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.common.Tracks
import androidx.media3.common.VideoSize
import androidx.media3.common.text.CueGroup
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DefaultDataSource
import androidx.media3.datasource.cache.CacheDataSource
import com.animux.app.data.downloads.DownloadsRuntime
import androidx.media3.datasource.DefaultHttpDataSource
import androidx.media3.exoplayer.DefaultLoadControl
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.analytics.AnalyticsListener
import androidx.media3.exoplayer.source.DefaultMediaSourceFactory
import androidx.media3.exoplayer.source.LoadEventInfo
import androidx.media3.exoplayer.source.MediaLoadData
import androidx.media3.exoplayer.upstream.DefaultLoadErrorHandlingPolicy
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File
import java.io.IOException

const val TAG = "Animux"

private val CAPTIONS = setOf(MimeTypes.APPLICATION_CEA608, MimeTypes.APPLICATION_CEA708)

/**
 * ExoPlayer behind [PlaybackEngine], with the setup the Phase 0 spike proved on the phone: a 5-minute
 * buffer, DefaultDataSource (file:// subtitles + http with the stream's headers), the subtitle's
 * real mime with SELECTION_FLAG_DEFAULT and the preferred audio language. One player per prepare.
 */
@androidx.annotation.OptIn(UnstableApi::class)
class AnimuxPlayer(context: Context, private val downloads: DownloadsRuntime? = null) : PlaybackEngine {
    private val context = context.applicationContext
    private val handler = Handler(Looper.getMainLooper())
    private val _player = MutableStateFlow<ExoPlayer?>(null)
    val player: StateFlow<ExoPlayer?> = _player

    override var listener: (EngineEvent) -> Unit = {}

    private var rebuffers = 0
    private var seekBuffers = 0
    private var wasReady = false
    private var seeking = false
    private var lastCueLogMs = 0L
    private var exoListener: Player.Listener? = null

    private val statusLine = object : Runnable {
        override fun run() {
            logStatus()
            handler.postDelayed(this, 5_000)
        }
    }

    override fun prepare(request: PlaybackRequest) {
        release()
        rebuffers = 0; seekBuffers = 0; wasReady = false; seeking = false
        val headers = buildMap {
            if (request.referer.isNotEmpty()) put("Referer", request.referer)
            if (request.origin.isNotEmpty()) put("Origin", request.origin)
        }
        // The proxy (127.0.0.1) ignores the headers; direct MP4 hosts need them.
        val http = DefaultHttpDataSource.Factory()
            // https→http would downgrade a stream; the loopback proxy never redirects (SEC-09).
            .setAllowCrossProtocolRedirects(false)
            .setDefaultRequestProperties(headers)
        val loadControl = DefaultLoadControl.Builder()
            .setBufferDurationsMs(50_000, 300_000, 2_500, 5_000)
            .setTargetBufferBytes(256 * 1024 * 1024)
            .setPrioritizeTimeOverSizeThresholds(true)
            .build()
        // A finished download plays from the download cache only (nothing is written while playing).
        val download = request.downloadId.takeIf { it.isNotEmpty() }?.let { downloads?.completedDownload(it) }
        if (request.downloadId.isNotEmpty() && download == null) {
            listener(EngineEvent.Failed("la descarga ya no está"))
            return
        }
        // DefaultDataSource reads file:// (the subtitle Python downloaded); an HTTP-only factory fails silently there.
        val upstream = DefaultDataSource.Factory(context, http)
        val dataSources: DataSource.Factory = if (download == null) upstream else CacheDataSource.Factory()
            .setCache(downloads!!.cache)
            .setUpstreamDataSourceFactory(upstream)
            .setCacheWriteDataSinkFactory(null)
        val sources = DefaultMediaSourceFactory(dataSources)
            .setLoadErrorHandlingPolicy(DefaultLoadErrorHandlingPolicy(6))
        val exo = ExoPlayer.Builder(context)
            .setLoadControl(loadControl)
            .setMediaSourceFactory(sources)
            .setAudioAttributes(
                AudioAttributes.Builder().setUsage(C.USAGE_MEDIA).setContentType(C.AUDIO_CONTENT_TYPE_MOVIE).build(),
                true,
            )
            .setHandleAudioBecomingNoisy(true)
            .build()
        // Dub modes start with text off; turning subs on in the menu picks the preferred language.
        exo.trackSelectionParameters = exo.trackSelectionParameters.buildUpon()
            .apply { if (request.audioLang.isNotEmpty()) setPreferredAudioLanguage(request.audioLang) }
            .apply { if (request.subtitleLang.isNotEmpty()) setPreferredTextLanguage(request.subtitleLang) }
            .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !request.subtitlesByDefault)
            .build()

        val item = download?.request?.toMediaItem()?.buildUpon() ?: MediaItem.Builder().setUri(request.url)
        if (download == null && request.hls) item.setMimeType(MimeTypes.APPLICATION_M3U8)
        if (request.subtitlePath.isNotEmpty()) {
            item.setSubtitleConfigurations(
                listOf(
                    MediaItem.SubtitleConfiguration.Builder(Uri.fromFile(File(request.subtitlePath)))
                        .setMimeType(request.subtitleMime)
                        .setLanguage(request.subtitleLang.ifEmpty { null })
                        .setSelectionFlags(if (request.subtitlesByDefault) C.SELECTION_FLAG_DEFAULT else 0)
                        .build(),
                ),
            )
        }
        val l = playerListener(exo)
        exoListener = l
        exo.addListener(l)
        exo.addAnalyticsListener(object : AnalyticsListener {
            override fun onLoadError(
                eventTime: AnalyticsListener.EventTime, loadEventInfo: LoadEventInfo,
                mediaLoadData: MediaLoadData, error: IOException, wasCanceled: Boolean,
            ) {
                if (BuildConfig.DEBUG) Log.e(
                    TAG,
                    "LOAD error scheme=${loadEventInfo.uri.scheme} type=${mediaLoadData.dataType} " +
                        "${error.javaClass.simpleName}: ${error.message}",
                )
            }
        })
        exo.setMediaItem(item.build(), (request.startS * 1000).toLong().coerceAtLeast(0))
        exo.prepare()
        exo.playWhenReady = true
        _player.value = exo
        if (BuildConfig.DEBUG) Log.i(TAG, "PLAYER prepare hls=${request.hls} start=${request.startS} sub=${request.subtitleMime} audio=${request.audioLang}")
        handler.post(statusLine)
    }

    private fun playerListener(exo: ExoPlayer) = object : Player.Listener {
        override fun onPlaybackStateChanged(state: Int) {
            when (state) {
                Player.STATE_READY -> {
                    wasReady = true
                    seeking = false
                    listener(EngineEvent.Ready)
                }
                Player.STATE_BUFFERING -> if (wasReady) {
                    if (seeking) seekBuffers++ else rebuffers++
                    if (BuildConfig.DEBUG) Log.i(TAG, "REBUFFER count=$rebuffers after_seek=$seekBuffers pos=${exo.currentPosition}")
                }
                Player.STATE_ENDED -> listener(EngineEvent.Ended)
            }
            logStatus()
        }

        override fun onIsPlayingChanged(isPlaying: Boolean) =
            listener(EngineEvent.Playing(isPlaying, exo.playWhenReady))

        override fun onTracksChanged(tracks: Tracks) {
            tracks.groups.filter { it.type == C.TRACK_TYPE_TEXT }.forEach { group ->
                for (i in 0 until group.length) {
                    val f = group.getTrackFormat(i)
                    if (BuildConfig.DEBUG) Log.i(TAG, "TEXT track mime=${f.sampleMimeType} lang=${f.language} selected=${group.isTrackSelected(i)} supported=${group.isTrackSupported(i)}")
                }
            }
            emitTracks(exo)
        }

        override fun onVideoSizeChanged(videoSize: VideoSize) = emitTracks(exo)

        override fun onCues(cueGroup: CueGroup) {
            val now = System.currentTimeMillis()
            val text = cueGroup.cues.joinToString(" | ") { it.text?.toString().orEmpty() }
            if (text.isNotBlank() && now - lastCueLogMs > 10_000) {
                lastCueLogMs = now
                if (BuildConfig.DEBUG) Log.i(TAG, "CUES n=${cueGroup.cues.size}")
            }
        }

        override fun onPlayerError(error: PlaybackException) {
            if (BuildConfig.DEBUG) Log.e(TAG, "PLAYER error=${error.errorCodeName} ${error.message}")
            listener(EngineEvent.Failed(describe(error)))
        }
    }

    private fun emitTracks(exo: ExoPlayer) {
        val groups = exo.currentTracks.groups
        val audio = buildList {
            groups.forEachIndexed { g, group ->
                if (group.type != C.TRACK_TYPE_AUDIO) return@forEachIndexed
                for (i in 0 until group.length) {
                    if (!group.isTrackSupported(i)) continue
                    val f = group.getTrackFormat(i)
                    val label = f.language?.takeIf { it != C.LANGUAGE_UNDETERMINED } ?: f.label ?: "original"
                    add(AudioTrack("$g:$i", label, group.isTrackSelected(i)))
                }
            }
        }.let { tracks ->
            // HLS variants repeat the same language once per quality: one entry per language, the playing one.
            tracks.groupBy { it.label }.values.map { same -> same.firstOrNull { it.selected } ?: same.first() }
        }
        // HLS streams announce an empty CEA-608 caption track; only real subtitles count (burned-in ones are video).
        val text = groups.filter { g ->
            g.type == C.TRACK_TYPE_TEXT && (0 until g.length).any { g.getTrackFormat(it).sampleMimeType !in CAPTIONS }
        }
        val textOn = C.TRACK_TYPE_TEXT !in exo.trackSelectionParameters.disabledTrackTypes && text.any { it.isSelected }
        val selected = text.firstNotNullOfOrNull { g -> (0 until g.length).firstOrNull { g.isTrackSelected(it) }?.let { g.getTrackFormat(it) } }
        val lang = (selected ?: text.firstOrNull()?.getTrackFormat(0))?.language
            ?.takeIf { it != C.LANGUAGE_UNDETERMINED }.orEmpty()
        listener(EngineEvent.Tracks(audio, text.isNotEmpty(), textOn, lang, exo.videoSize.height))
    }

    private fun describe(error: PlaybackException): String = when (error.errorCode) {
        PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_FAILED,
        PlaybackException.ERROR_CODE_IO_NETWORK_CONNECTION_TIMEOUT -> "sin red (${error.errorCodeName})"
        PlaybackException.ERROR_CODE_IO_BAD_HTTP_STATUS -> "el servidor rechazó el video (${error.errorCodeName})"
        else -> error.errorCodeName
    }

    override val positionS: Double get() = (_player.value?.currentPosition ?: 0L) / 1000.0

    override val durationS: Double
        get() = _player.value?.duration?.takeIf { it != C.TIME_UNSET && it > 0 }?.div(1000.0) ?: 0.0

    override val bufferedS: Double get() = (_player.value?.bufferedPosition ?: 0L) / 1000.0

    override fun play() { _player.value?.play() }

    override fun pause() { _player.value?.pause() }

    override fun seekTo(positionS: Double) {
        val exo = _player.value ?: return
        seeking = true
        exo.seekTo((positionS * 1000).toLong())
    }

    override fun setSubtitles(on: Boolean) {
        val exo = _player.value ?: return
        exo.trackSelectionParameters = exo.trackSelectionParameters.buildUpon()
            .setTrackTypeDisabled(C.TRACK_TYPE_TEXT, !on).build()
        emitTracks(exo)
    }

    override fun selectAudio(id: String) {
        val exo = _player.value ?: return
        val (g, i) = id.split(":").mapNotNull { it.toIntOrNull() }.takeIf { it.size == 2 } ?: return
        val group = exo.currentTracks.groups.getOrNull(g)?.takeIf { it.type == C.TRACK_TYPE_AUDIO } ?: return
        exo.trackSelectionParameters = exo.trackSelectionParameters.buildUpon()
            .setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, i)).build()
    }

    override fun release() {
        handler.removeCallbacks(statusLine)
        val exo = _player.value ?: return
        logStatus()
        exoListener?.let { exo.removeListener(it) }
        exoListener = null
        _player.value = null
        exo.release()
        if (BuildConfig.DEBUG) Log.i(TAG, "PLAYER released rebuffers=$rebuffers after_seek=$seekBuffers")
    }

    private fun logStatus() {
        val exo = _player.value ?: return
        val state = when (exo.playbackState) {
            Player.STATE_READY -> "READY"
            Player.STATE_BUFFERING -> "BUFFERING"
            Player.STATE_ENDED -> "ENDED"
            else -> "IDLE"
        }
        val texts = exo.currentTracks.groups.count { it.type == C.TRACK_TYPE_TEXT && it.isSelected }
        val audio = exo.currentTracks.groups.firstOrNull { it.type == C.TRACK_TYPE_AUDIO && it.isSelected }
            ?.let { g -> (0 until g.length).firstOrNull { g.isTrackSelected(it) }?.let { g.getTrackFormat(it).language } }
        if (BuildConfig.DEBUG) Log.i(
            TAG,
            "PLAYER state=$state playing=${exo.isPlaying} pos=${exo.currentPosition} buffered=${exo.bufferedPosition} " +
                "ahead=${(exo.bufferedPosition - exo.currentPosition) / 1000}s rebuffers=$rebuffers after_seek=$seekBuffers " +
                "audio=$audio text_selected=$texts height=${exo.videoSize.height}",
        )
    }
}
