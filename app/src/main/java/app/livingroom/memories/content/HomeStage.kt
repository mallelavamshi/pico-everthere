package app.livingroom.memories.content

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import app.livingroom.memories.platform.SpatialApplication
import com.pico.spatial.core.ecs.AttachmentPanelComponent
import com.pico.spatial.ui.foundation.content.SpatialView
import com.pico.spatial.ui.foundation.content.panelSize
import com.pico.spatial.ui.foundation.gesture.TargetEntity
import com.pico.spatial.ui.foundation.gesture.detectSpatialTapGesture
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/**
 * Full-space living room: room model, image-based light, and the avatar driven by [LivingRoomDirector].
 * Getting about: tap the floor to go there, tap the armchair to sit, or use the walk pad near your hands.
 * Talk on the pad starts a voice conversation with her ([GrandmaAgent]).
 */
@Composable
fun HomeStage() {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val director = remember {
        LivingRoomDirector(SpatialApplication.instance).also { d ->
            d.askMic = { context.findActivity()?.requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), MIC_REQUEST) }
        }
    }
    val padSize = panelSize(280.dp, 340.dp)
    DisposableEffect(director) { onDispose { director.dispose() } }
    SpatialView(
        modifier = Modifier.pointerInput(director) {
            detectSpatialTapGesture(
                context = context,
                targetedToEntity = TargetEntity.any(),
                onTap = { tap -> director.onTap(tap.targetEntity, tap.position.toString()) },
            )
        },
        attachments = {
            AttachmentPanel(id = WALK_PAD, size = padSize, alignment = AttachmentPanelComponent.Alignment.CENTER) {
                WalkPad(director.walkUi, director::walk, director::toggleTalk)
            }
        },
        initial = { content, attachments ->
            val entities = director.load()
            entities.forEach { content.addEntity(it) }
            attachments.entity(WALK_PAD)?.let { pad -> director.attachPad(pad); content.addEntity(pad) }
            scope.launch(Dispatchers.Main) { director.run() }
        },
    )
}

private const val WALK_PAD = "walk-pad"
private const val MIC_REQUEST = 7

private fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}
