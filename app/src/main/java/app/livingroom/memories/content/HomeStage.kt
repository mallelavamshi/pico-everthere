package app.livingroom.memories.content

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import app.livingroom.memories.platform.SpatialApplication
import com.pico.spatial.ui.foundation.content.SpatialView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** Full-space living room: room model, image-based light, and the avatar driven by [LivingRoomDirector]. */
@Composable
fun HomeStage() {
    val scope = rememberCoroutineScope()
    val director = remember { LivingRoomDirector(SpatialApplication.instance) }
    DisposableEffect(director) { onDispose { director.dispose() } }
    SpatialView(
        initial = { content, _ ->
            val entities = director.load()
            entities.forEach { content.addEntity(it) }
            scope.launch(Dispatchers.Main) { director.run() }
        }
    )
}
