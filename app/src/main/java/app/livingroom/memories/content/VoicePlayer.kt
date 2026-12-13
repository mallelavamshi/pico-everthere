package app.livingroom.memories.content

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.util.Log
import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.LoadType
import com.pico.spatial.core.ecs.audio.AudioPlayerController
import com.pico.spatial.core.ecs.resource.AudioResource
import java.io.File

/**
 * Plays pre-rendered voice lines. Prefers PICO spatial audio from Tia's position
 * (ObjectAudioComponent on the source entity); if the SDK refuses every way of loading
 * the files, falls back to Android's MediaPlayer (not positional) so the scene still talks.
 * [play]/[stop]/[positionMs]/[isDone] must be called from the main thread.
 */
class VoicePlayer(private val context: Context) {
    private val pico = HashMap<String, AudioResource>()
    private val media = HashMap<String, MediaPlayer>()
    private var source: Entity? = null
    private var picoCtl: AudioPlayerController? = null
    private var playing: MediaPlayer? = null
    private var started = false
    var mode = "none"
        private set

    /** Loads every line. Safe to call off the main thread. */
    fun load(ids: Collection<String>, source: Entity) {
        this.source = source
        if (ids.isEmpty()) return
        val way = probe(ids.first())
        if (way != null) {
            for (id in ids) if (!pico.containsKey(id)) runCatching { pico[id] = way(id) }
                .onFailure { Log.e(TAG, "audio load $id failed", it) }
            mode = "pico"
        } else {
            mode = "android"
            for (id in ids) prepareMedia(id)?.let { media[id] = it }
            Log.w(TAG, "SDK audio refused every format/path; MediaPlayer ready for ${media.keys}")
        }
    }

    /** Finds a loader the SDK accepts; returns a function that loads a line id, or null. */
    private fun probe(id: String): ((String) -> AudioResource)? {
        for (ext in FORMATS) {
            val ways: List<Pair<String, (String) -> AudioResource>> = listOf(
                "asset-url" to { i -> AudioResource.load(name = i, path = "asset://voice/$i$ext", loadType = LoadType.FROM_ASSETS) },
                "assets" to { i -> AudioResource.load(name = i, path = "voice/$i$ext", loadType = LoadType.FROM_ASSETS) },
                "storage" to { i -> AudioResource.load(name = i, path = copyOut("voice/$i$ext").absolutePath, loadType = LoadType.FROM_STORAGE) },
            )
            for ((label, fn) in ways) {
                try {
                    pico[id] = fn(id)
                    Log.i(TAG, "audio $ext via $label: OK")
                    return fn
                } catch (t: Throwable) {
                    Log.w(TAG, "audio $ext via $label: ${t.message}")
                }
            }
        }
        return null
    }

    private fun copyOut(asset: String): File {
        val f = File(context.filesDir, asset)
        if (!f.exists()) {
            f.parentFile?.mkdirs()
            context.assets.open(asset).use { i -> f.outputStream().use { o -> i.copyTo(o) } }
        }
        return f
    }

    private fun prepareMedia(id: String): MediaPlayer? {
        for (ext in FORMATS) {
            try {
                val mp = MediaPlayer()
                context.assets.openFd("voice/$id$ext").use { mp.setDataSource(it.fileDescriptor, it.startOffset, it.length) }
                mp.setAudioAttributes(
                    AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
                )
                mp.prepare()
                return mp
            } catch (t: Throwable) {
                Log.w(TAG, "MediaPlayer $id$ext: ${t.message}")
            }
        }
        return null
    }

    fun play(id: String): Boolean {
        stop()
        started = false
        val r = pico[id]
        val src = source
        if (r != null && src != null) {
            try {
                picoCtl = src.playAudio(r)
                started = true
                return true
            } catch (t: Throwable) {
                Log.e(TAG, "playAudio failed", t)
            }
        }
        val mp = media[id] ?: prepareMedia(id)?.also { media[id] = it } ?: return false
        return try {
            mp.seekTo(0)
            mp.start()
            playing = mp
            started = true
            true
        } catch (t: Throwable) {
            Log.e(TAG, "MediaPlayer start failed", t)
            false
        }
    }

    /** Playback position scaled to milliseconds of a line [expectedMs] long, or -1 if unknown. */
    fun positionMs(expectedMs: Int): Double {
        playing?.let { return runCatching { it.currentPosition.toDouble() }.getOrDefault(-1.0) }
        val c = picoCtl ?: return -1.0
        return try {
            val dur = c.getDuration()
            val pos = c.getCurrentPosition()
            if (dur > 0 && pos > 0) pos.toDouble() * expectedMs / dur else -1.0
        } catch (_: Throwable) { -1.0 }
    }

    /** True once the current line has finished (or nothing is playing). */
    fun isDone(): Boolean {
        if (!started) return true
        playing?.let { return runCatching { !it.isPlaying }.getOrDefault(true) }
        val c = picoCtl ?: return true
        return runCatching { c.isCompleted() || !c.isPlaying() }.getOrDefault(true)
    }

    fun describe(): String = "mode=$mode lines=${if (mode == "pico") pico.keys else media.keys}"

    fun stop() {
        runCatching { picoCtl?.stop(); picoCtl?.close() }
        picoCtl = null
        runCatching { playing?.pause() }
        playing = null
        started = false
    }

    fun release() {
        stop()
        pico.values.forEach { runCatching { it.close() } }
        pico.clear()
        media.values.forEach { runCatching { it.release() } }
        media.clear()
    }

    companion object {
        private const val TAG = "LivingRoom"
        private val FORMATS = listOf(".ogg")
    }
}
