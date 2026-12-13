package com.animux.app.data

private val LEADING_NUMBER = Regex("""^\s*-?(\d*\.?\d*)""")
private val DIGITS_AND_DOTS = Regex("""[0-9.]+""")

/** The value `sort -n` ranks a line by: its leading number, 0 when there is none. */
private fun sortNKey(line: String): Double {
    val match = LEADING_NUMBER.find(line)?.value?.trim().orEmpty()
    return match.toDoubleOrNull() ?: 0.0
}

/**
 * The episode total sent to the library, exactly as the desktop's `library_total_from_episodes`:
 * the last line of the list after `sort -n` (ties fall back to plain text order, as sort does),
 * sent verbatim if it is only digits and dots ("13", "12.5"), else nothing. It is the last episode
 * number, not the count: `[1..12, 12.5, 13]` gives "13", a list starting at 0 gives its last number.
 * null means "unknown": Python then keeps the total already stored.
 */
fun libraryTotal(numbers: List<String>): String? {
    val last = numbers.maxWithOrNull(compareBy<String>({ sortNKey(it) }, { it })) ?: return null
    return last.takeIf { DIGITS_AND_DOTS.matches(it) }
}
