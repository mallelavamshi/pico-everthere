package app.livingroom.memories.content

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/** Walk-pad commands: step the way you look, back, sideways; sit in the armchair or get up. */
enum class WalkCmd { AHEAD, BACK, LEFT, RIGHT, SIT, STAND }

/** What the walk pad shows; the director updates it on the main thread. */
class WalkUi {
    var seated by mutableStateOf(true)
    var note by mutableStateOf(TIP)
    /** Open: the full pad. Folded: a small "Walk" button, so the pad doesn't hide the room (or grandma). */
    var open by mutableStateOf(true)
    /** Counts uses, so the fold timer restarts on every press. */
    var uses by mutableStateOf(0)
    /** A conversation with grandma is on (connecting, listening or she is talking). */
    var talking by mutableStateOf(false)
    /** How the conversation is going, e.g. "Listening: just talk". Empty when there's nothing to say. */
    var talkNote by mutableStateOf("")
    /** The last thing said in the conversation. */
    var caption by mutableStateOf("")

    companion object {
        const val TIP = "Tap the floor to go there, or the armchair to sit."
        const val EDGE = "You are at the edge of your play area. Walk with the arrows instead (in the emulator, Ctrl+R puts you back in the middle)."
        const val BLOCKED = "Something is in the way."
        const val CLOSE = "That's a little close to Grandma. Pick a spot further away."
        const val MIC = "Allow the microphone, then tap Talk again."
        const val CONNECTING = "Calling Grandma..."
        const val LISTENING = "Listening: just talk."
        const val SPEAKING = "Grandma is talking. Speak to interrupt her."
        const val FAILED = "Couldn't reach Grandma. Tap Talk to try again."
    }
}

private val Ink = Color(0xFFF4EEE6)
private val Glass = Color(0xE6201C19)
private val Key = Color(0x33FFFFFF)
private val Warm = Color(0xCCB0603A)

/**
 * A small panel that stays near the user's hands: arrows to walk, a button to sit or stand, and Talk to
 * start or end a conversation with grandma. It folds into "Walk" and "Talk" buttons after [FOLD_AFTER_MS]
 * without use (and as soon as a conversation starts); "Walk" opens it again. Folded, it shows how the
 * conversation is going and the last thing said.
 */
@Composable
fun WalkPad(ui: WalkUi, onCmd: (WalkCmd) -> Unit, onTalk: () -> Unit) {
    LaunchedEffect(ui.open, ui.uses) {
        if (ui.open) { delay(FOLD_AFTER_MS); ui.open = false }
    }
    val use: (WalkCmd) -> Unit = { ui.uses++; onCmd(it) }
    val talk: () -> Unit = { ui.uses++; onTalk() }
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
        if (ui.open) FullPad(ui, use, talk)
        else Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            TalkStatus(ui)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Pill("Walk") { ui.open = true }
                Pill(if (ui.talking) "End talk" else "Talk", strong = !ui.talking, onClick = talk)
            }
        }
    }
}

/** How the conversation is going and the last thing said, on a dark card; nothing when both are empty. */
@Composable
private fun TalkStatus(ui: WalkUi) {
    if (ui.talkNote.isEmpty() && ui.caption.isEmpty()) return
    Column(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(Glass).padding(horizontal = 14.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        if (ui.talkNote.isNotEmpty()) BasicText(ui.talkNote, style = TextStyle(color = Ink.copy(alpha = 0.75f), fontSize = 13.sp))
        if (ui.caption.isNotEmpty()) BasicText(ui.caption, maxLines = 4, style = TextStyle(color = Ink, fontSize = 15.sp))
    }
}

@Composable
private fun Pill(label: String, strong: Boolean = false, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .clip(RoundedCornerShape(24.dp))
            .background(if (strong) Warm else Glass)
            .clickable(onClick = onClick)
            .padding(horizontal = 26.dp, vertical = 14.dp),
        contentAlignment = Alignment.Center,
    ) {
        BasicText(label, style = TextStyle(color = Ink, fontSize = 20.sp, fontWeight = FontWeight.Medium))
    }
}

@Composable
private fun FullPad(ui: WalkUi, onCmd: (WalkCmd) -> Unit, onTalk: () -> Unit) {
    Column(
        modifier = Modifier
            .clip(RoundedCornerShape(28.dp))
            .background(Glass)
            .padding(16.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Spacer(Modifier.size(KEY))
            Pad("▲") { onCmd(WalkCmd.AHEAD) }
            Spacer(Modifier.size(KEY))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pad("◀") { onCmd(WalkCmd.LEFT) }
            Pad("▼") { onCmd(WalkCmd.BACK) }
            Pad("▶") { onCmd(WalkCmd.RIGHT) }
        }
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(52.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(Key)
                .clickable { onCmd(if (ui.seated) WalkCmd.STAND else WalkCmd.SIT) },
            contentAlignment = Alignment.Center,
        ) {
            BasicText(if (ui.seated) "Stand up" else "Sit in the armchair",
                style = TextStyle(color = Ink, fontSize = 20.sp, fontWeight = FontWeight.Medium))
        }
        BasicText(ui.note, style = TextStyle(color = Ink.copy(alpha = 0.8f), fontSize = 14.sp, textAlign = TextAlign.Center),
            modifier = Modifier.fillMaxWidth())
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Box(
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp)
                    .clip(RoundedCornerShape(18.dp))
                    .background(if (ui.talking) Key else Warm)
                    .clickable { ui.open = false; onTalk() },
                contentAlignment = Alignment.Center,
            ) {
                BasicText(if (ui.talking) "End talk" else "Talk to Grandma",
                    style = TextStyle(color = Ink, fontSize = 18.sp, fontWeight = FontWeight.Medium))
            }
            BasicText("Hide", style = TextStyle(color = Ink.copy(alpha = 0.6f), fontSize = 14.sp, textAlign = TextAlign.Center),
                modifier = Modifier.clip(RoundedCornerShape(10.dp)).clickable { ui.open = false }.padding(horizontal = 10.dp, vertical = 4.dp))
        }
    }
}

private const val FOLD_AFTER_MS = 20_000L

private val KEY = 64.dp

@Composable
private fun Pad(label: String, onClick: () -> Unit) {
    Box(
        modifier = Modifier
            .size(KEY)
            .clip(RoundedCornerShape(18.dp))
            .background(Key)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        BasicText(label, style = TextStyle(color = Ink, fontSize = 26.sp))
    }
}
