package com.animux.app.ui.player

/** What the view model asks the engine to play: a resolved, ready-to-load stream. */
data class PlaybackRequest(
    val url: String,
    val hls: Boolean,
    val subtitlePath: String,
    val subtitleMime: String,
    val audioLang: String,
    val startS: Double,
    /** Direct files (MP4) need the stream's headers; the local proxy does not. */
    val referer: String = "",
    val origin: String = "",
    val subtitleLang: String = "",
    /** Sub modes show the subtitle track at once; dub modes start with text off (the menu turns it on). */
    val subtitlesByDefault: Boolean = true,
    /** A finished download's id: play it from the download cache, with no network. */
    val downloadId: String = "",
)

data class AudioTrack(val id: String, val label: String, val selected: Boolean)

/** Engine callbacks, always delivered on the main thread. */
sealed interface EngineEvent {
    data object Ready : EngineEvent
    data object Ended : EngineEvent
    data class Playing(val playing: Boolean, val playWhenReady: Boolean) : EngineEvent
    data class Failed(val message: String) : EngineEvent
    data class Tracks(
        val audio: List<AudioTrack>,
        val hasSubtitles: Boolean,
        val subtitlesOn: Boolean,
        /** Language of the selected text track, else of the first available one. */
        val subtitleLang: String,
        val videoHeight: Int,
    ) : EngineEvent
}

/**
 * The player behind a small interface so [PlayerViewModel] runs on the JVM with a fake;
 * [AnimuxPlayer] implements it with ExoPlayer. Times are in seconds; a duration of 0 means unknown.
 */
interface PlaybackEngine {
    var listener: (EngineEvent) -> Unit
    fun prepare(request: PlaybackRequest)
    val positionS: Double
    val durationS: Double
    val bufferedS: Double
    fun play()
    fun pause()
    fun seekTo(positionS: Double)
    fun setSubtitles(on: Boolean)
    fun selectAudio(id: String)
    fun release()
}
