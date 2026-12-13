package com.animux.app.ui.episodes

import com.animux.app.data.ServerOption

/** Labels for the calidad menu: duplicates get a running number, quality is appended when known. */
fun serverLabels(servers: List<ServerOption>): List<String> {
    val total = servers.groupingBy { it.label }.eachCount()
    val seen = mutableMapOf<String, Int>()
    return servers.map { o ->
        val base = if ((total[o.label] ?: 0) > 1) "${o.label} ${seen.merge(o.label, 1, Int::plus)}" else o.label
        if (o.quality.isNotEmpty()) "$base · ${o.quality}" else base
    }
}
