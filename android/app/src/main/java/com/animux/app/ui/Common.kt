package com.animux.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.height
import com.animux.app.ui.theme.TextMuted
import com.animux.app.ui.theme.Lines
import com.animux.app.ui.theme.Yellow

/** Terminal-style failure line with a retry action of at least 48 dp. */
@Composable
fun ErrorLine(message: String, onRetry: () -> Unit, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("✗ $message · reintenta", color = MaterialTheme.colorScheme.error, fontSize = 13.sp)
        Box(
            Modifier.heightIn(min = 48.dp).border(BorderStroke(1.dp, Lines), RoundedCornerShape(6.dp))
                .clickable(onClick = onRetry).padding(horizontal = 16.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text("reintentar", color = Yellow, fontSize = 14.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
fun StatusLine(text: String, modifier: Modifier = Modifier) {
    Text(text, color = TextMuted, fontSize = 12.sp, modifier = modifier)
}
