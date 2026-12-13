package com.animux.app.ui

import com.animux.app.data.LibraryEntry
import com.animux.app.data.Resume
import com.animux.app.ui.player.nextEpisode

/** Same threshold as `mobile_api._WATCHED_FRACTION`. */
const val WATCHED_FRACTION = 0.9

/**
 * Where "seguir" goes. [episode] null = the show, but the next episode is not knowable without the
 * list. [resume] is non-null only when reopening an unfinished episode, so only then a time is shown.
 */
data class ContinuePoint(val episode: String?, val resume: Resume?)

/**
 * The resume point names an episode already finished: marked watched, or saved at ≥ 90 % (Python
 * keeps `resume` there, e.g. the user quit during the credits or left before the next one saved).
 */
fun resumeFinished(entry: LibraryEntry, resume: Resume): Boolean =
    resume.episode in entry.watchedEpisodes ||
        (resume.durationS > 0 && resume.positionS >= WATCHED_FRACTION * resume.durationS)

/**
 * The one rule behind Episodios' "▶ seguir" and Inicio's "$ continuar":
 * - an unfinished resume: that episode, at its time;
 * - a finished resume: the next episode in numeric order, else the first unseen one, no time;
 * - no resume: the first unseen one.
 * [numbers] null = the list is not loaded (Inicio): a finished episode N then leads to N + 1 only
 * when N is an integer below the stored total, else to the show with no episode and no time.
 */
fun continuePoint(entry: LibraryEntry?, numbers: List<String>?): ContinuePoint? {
    val resume = entry?.resume?.takeIf { it.episode.isNotEmpty() }
    if (resume != null && !resumeFinished(entry, resume)) return ContinuePoint(resume.episode, resume)
    if (numbers != null) {
        val watched = entry?.watchedEpisodes.orEmpty()
        val target = resume?.let { nextEpisode(numbers, it.episode) }
            ?: numbers.firstOrNull { it !in watched }
        return target?.let { ContinuePoint(it, null) }
    }
    if (resume == null) return null
    val n = resume.episode.toIntOrNull()
    val total = entry.totalEpisodes
    return if (n != null && total != null && n < total) ContinuePoint((n + 1).toString(), null) else ContinuePoint(null, null)
}
