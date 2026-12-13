package com.animux.app.ui.search

import java.text.Normalizer

private fun fold(c: Char): Char {
    val base = Normalizer.normalize(c.toString(), Normalizer.Form.NFD).first()
    return base.lowercaseChar()
}

/**
 * fzf-style highlight: ranges (one per matched character, indices into [title]) or empty when the
 * query does not match. A contiguous match is preferred (one range); otherwise each query
 * character is matched in order. Case- and accent-insensitive; whitespace in the query is ignored.
 */
fun highlight(query: String, title: String): List<IntRange> {
    val q = query.filterNot { it.isWhitespace() }.map(::fold)
    if (q.isEmpty()) return emptyList()
    val t = title.map(::fold)

    for (start in 0..t.size - q.size) {
        if (q.indices.all { t[start + it] == q[it] }) return listOf(start until start + q.size)
    }
    val out = ArrayList<IntRange>(q.size)
    var from = 0
    for (c in q) {
        var i = from
        while (i < t.size && t[i] != c) i++
        if (i == t.size) return emptyList()
        out += i..i
        from = i + 1
    }
    return out
}
