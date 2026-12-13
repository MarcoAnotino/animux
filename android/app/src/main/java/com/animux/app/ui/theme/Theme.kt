package com.animux.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val AnimuxColors = darkColorScheme(
    primary = Accent,
    onPrimary = Background,
    secondary = Cyan,
    onSecondary = Background,
    tertiary = Green,
    background = Background,
    onBackground = TextPrimary,
    surface = Surface,
    onSurface = TextPrimary,
    surfaceVariant = Surface,
    onSurfaceVariant = TextMuted,
    outline = Lines,
    outlineVariant = LinesStrong,
    error = Color(0xFFFF6B7A),
)

@Composable
fun AnimuxTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = AnimuxColors, typography = AnimuxTypography, content = content)
}
