package app.livingroom.memories.content

import android.content.Context
import android.util.Log
import android.view.Choreographer
import com.pico.spatial.core.ecs.BlendShapeControllerComponent
import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.ImageBasedLightSource
import com.pico.spatial.core.ecs.LoadType
import com.pico.spatial.core.ecs.ObjectAudioComponent
import com.pico.spatial.core.ecs.StageEnvironmentLightingComponent
import com.pico.spatial.core.ecs.TransformComponent
import com.pico.spatial.core.ecs.animation.AnimationPlayConfig
import com.pico.spatial.core.ecs.animation.AnimationPlaybackController
import com.pico.spatial.core.ecs.animation.AnimationTransitionMode
import com.pico.spatial.core.ecs.resource.AnimationResource
import com.pico.spatial.core.ecs.resource.TextureResource
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Vector3
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.random.Random

/**
 * Runs the test scene: the avatar (grandma when bundled, else Tia) walks in, sits on the couch
 * facing the user, blinks, and says a few pre-recorded lines with lip-sync.
 *
 * Coordinates are stage space: metres, origin at the user's feet, +Z toward the user,
 * so the couch (room.glb) sits in front of the user at z = -2.
 * Everything that touches animation runs on the main thread (SDK rule).
 */
class LivingRoomDirector(private val context: Context) {

    private data class P(val x: Float, val z: Float)

    /** What the director needs to know about an avatar model. */
    private data class Avatar(
        val asset: String,
        /** Seat height (m) the sitting clips are made for. */
        val seatHeight: Float,
        /** Walking speed (m/s) that matches the in-place walk clip's stride. */
        val walkSpeed: Double,
        /** Mouth position while seated, in the model's own space (voice source). */
        val mouth: Vector3,
        /** How far behind where she stops (m) the sit-down clip puts her seated hips. */
        val sitBack: Float,
    )

    private val bundled = runCatching { context.assets.list("")?.toSet() }.getOrNull().orEmpty()
    /** Use the designed living room when its GLB is bundled (a third-party model: never committed);
     *  otherwise fall back to the simple modelled room. */
    private val usingDesigned = DESIGNED_ROOM in bundled
    private val avatar = if (GRANDMA.asset in bundled) GRANDMA else TIA
    /** Walk route: the room's approach, then the stop point in front of the seat for this avatar's sit-down. */
    private val path = (if (usingDesigned) DESIGNED_APPROACH else APPROACH).let { route ->
        val seat = if (usingDesigned) DESIGNED_SIT else SIMPLE_SIT
        route + P(seat.x, seat.z + avatar.sitBack)
    }
    /** How far to lower the avatar while seated so her sit pose meets this room's seat. */
    private val seatDrop = avatar.seatHeight - if (usingDesigned) DESIGNED_SEAT else SIMPLE_SEAT

    /** A face mesh and how many blend shapes it has (the app's shapes come first, in FaceShapes order). */
    private class Face(val c: BlendShapeControllerComponent, n: Int) {
        val pad: List<Float> = List(maxOf(0, n - FaceShapes.COUNT)) { 0f }
    }

    private var avatarRoot: Entity? = null
    private var skeleton: Entity? = null
    private var voiceEntity: Entity? = null
    private val clips = HashMap<String, AnimationResource>()
    private val voice = VoicePlayer(context)
    private val faces = ArrayList<Face>()
    private var lines: Map<String, VoiceLine> = emptyMap()
    private var current: AnimationPlaybackController? = null
    private var currentClip = ""
    @Volatile private var disposed = false

    // ---- scene state
    private var posX = path[0].x
    private var posZ = path[0].z
    private var posY = 0f
    private var yawDeg = 90f
    private val weights = FloatArray(FaceShapes.COUNT)
    private val targets = FloatArray(FaceShapes.COUNT)
    private var nextBlinkAt = 2.0
    private var blinkStart = -1.0
    private var faceSearchFrames = 0
    private var lastFaceLog = 0.0

    /** Loads lighting, room, avatar and voice; returns the entities to add to the view. */
    suspend fun load(): List<Entity> {
        val out = ArrayList<Entity>()
        try {
            val tex = withContext(Dispatchers.IO) {
                TextureResource.load(path = IBL_PATH, loadType = LoadType.FROM_ASSETS)
            }
            val ibl = Entity()
            tex.use {
                ibl.components.set(
                    StageEnvironmentLightingComponent::class.java,
                    StageEnvironmentLightingComponent(ImageBasedLightSource.Single(it), IBL_EXPONENT),
                )
            }
            out += ibl
        } catch (t: Throwable) {
            Log.e(TAG, "IBL load failed", t)
        }
        try {
            val roomAsset = if (usingDesigned) DESIGNED_ROOM else "room.glb"
            Log.i(TAG, "room: $roomAsset")
            out += withContext(Dispatchers.IO) { Entity.load("asset://$roomAsset") }
        } catch (t: Throwable) {
            Log.e(TAG, "room.glb load failed", t)
        }
        try {
            Log.i(TAG, "avatar: ${avatar.asset} seatDrop=$seatDrop")
            val t = withContext(Dispatchers.IO) { Entity.load("asset://${avatar.asset}") }
            setupAvatar(t)
            out += t
        } catch (t: Throwable) {
            Log.e(TAG, "${avatar.asset} load failed", t)
        }
        try {
            lines = withContext(Dispatchers.IO) { VoiceLine.loadAll(context) }
            val src = voiceEntity
            if (src != null) withContext(Dispatchers.IO) { voice.load(lines.keys.sorted(), src) }
            Log.i(TAG, "voice lines: ${lines.keys} ${voice.describe()}")
        } catch (t: Throwable) {
            Log.e(TAG, "voice load failed", t)
        }
        return out
    }

    private fun setupAvatar(root: Entity) {
        avatarRoot = root
        placeAvatar()
        val skel = root.findSkeletonRootEntity(true).firstOrNull() ?: root
        skeleton = skel
        val res = skel.getAnimationResources()
        res.forEach { clips[it.getName()] = it }
        Log.i(TAG, "skeleton=${skel.getName()} clips=${clips.keys}")

        voiceEntity = Entity().also { v ->
            v.setName("AvatarVoice")
            v.components.set(
                TransformComponent::class.java,
                TransformComponent(avatar.mouth, EulerAngles(0f, 0f, 0f), Vector3(1f)),
            )
            v.components.set(ObjectAudioComponent::class.java, ObjectAudioComponent())
            root.addChild(v)
        }
        findFaces()
    }

    /** Attaches blend-shape controllers to every skinned mesh that has the app's 21 face shapes. */
    private fun findFaces() {
        val root = avatarRoot ?: return
        faces.clear()
        val meshes = root.findSkinnedMeshEntity(true)
        for (m in meshes) {
            var c = m.components[BlendShapeControllerComponent::class.java]
            if (c == null) {
                c = BlendShapeControllerComponent()
                m.components.set(BlendShapeControllerComponent::class.java, c)
            }
            val n = c.getBlendShapeWeights().size
            if (faceSearchFrames == 0 || n > 0) Log.i(TAG, "mesh ${m.getName()} blendShapes=$n")
            if (n >= FaceShapes.COUNT) faces += Face(c, n)
        }
        Log.i(TAG, "face meshes with blend shapes: ${faces.size} of ${meshes.size}")
    }

    private fun placeAvatar() {
        avatarRoot?.components?.get(TransformComponent::class.java)?.apply {
            setPosition(Vector3(posX, posY, posZ))
            setEulerAngles(EulerAngles(0f, yawDeg, 0f))
        }
    }

    private fun play(name: String, fade: Float, once: Boolean = false) {
        val skel = skeleton ?: return
        val base = clips[name] ?: run { Log.w(TAG, "missing clip $name"); return }
        val res = if (once) base.repeat(0) else base
        current = skel.playAnimation(res, AnimationPlayConfig(fade, AnimationTransitionMode.CROSSFADE, 0, 1f))
        currentClip = name
        Log.i(TAG, "play $name once=$once")
    }

    // ------------------------------------------------------------------ main loop
    private suspend fun frame(): Long = suspendCancellableCoroutine { cont ->
        val cb = Choreographer.FrameCallback { t -> if (cont.isActive) cont.resume(t) }
        Choreographer.getInstance().postFrameCallback(cb)
        cont.invokeOnCancellation { Choreographer.getInstance().removeFrameCallback(cb) }
    }

    private enum class Phase { WAIT, WALK, TURN, SIT, SEATED }

    /** Runs the scene forever. Call on the main thread. */
    suspend fun run() {
        if (avatarRoot == null) return
        var phase = Phase.WAIT
        var phaseStart = 0.0
        var seg = 0
        var segT = 0f
        var turnFrom = 0f
        var sitDuration = 1.5
        // conversation
        val order = lines.keys.sorted()
        var lineIdx = 0
        var speaking: VoiceLine? = null
        var speakStart = 0.0
        var speakReported = 0L
        var nextLineAt = Double.MAX_VALUE

        val t0 = frame()
        var last = t0
        play("stand_idle", 0f)
        while (!disposed) {
            val now = frame()
            val dt = ((now - last) / 1e9).coerceIn(0.0, 0.1)
            last = now
            val t = (now - t0) / 1e9
            if (faces.isEmpty() && faceSearchFrames < 120 && faceSearchFrames++ % 15 == 0) findFaces()

            when (phase) {
                Phase.WAIT -> if (t > START_DELAY) {
                    phase = Phase.WALK; phaseStart = t; play("walk", 0.35f)
                }
                Phase.WALK -> {
                    var step = (avatar.walkSpeed * dt).toFloat()
                    while (step > 0f && seg < path.size - 1) {
                        val a = path[seg]; val b = path[seg + 1]
                        val len = hypot(b.x - a.x, b.z - a.z)
                        val left = (1f - segT) * len
                        if (step < left) { segT += step / len; step = 0f } else { step -= left; seg++; segT = 0f }
                    }
                    if (seg >= path.size - 1) {
                        posX = path.last().x; posZ = path.last().z
                        phase = Phase.TURN; phaseStart = t; turnFrom = yawDeg
                        play("stand_idle", 0.3f)
                    } else {
                        val a = path[seg]; val b = path[seg + 1]
                        posX = a.x + (b.x - a.x) * segT
                        posZ = a.z + (b.z - a.z) * segT
                        val ahead = lookAhead(seg, segT, LOOK_AHEAD)
                        val want = Math.toDegrees(atan2((ahead.x - posX).toDouble(), (ahead.z - posZ).toDouble())).toFloat()
                        yawDeg = approachAngle(yawDeg, want, (TURN_RATE * dt).toFloat())
                    }
                    placeAvatar()
                }
                Phase.TURN -> {
                    val k = ((t - phaseStart) / TURN_TIME).coerceIn(0.0, 1.0).toFloat()
                    val e = k * k * (3 - 2 * k)
                    yawDeg = turnFrom + shortest(turnFrom, 0f) * e
                    placeAvatar()
                    if (k >= 1f) {
                        phase = Phase.SIT; phaseStart = t
                        play("sit_down", 0.25f, once = true)
                        sitDuration = (current?.getDuration()?.toDouble()?.takeIf { it > 0.1 } ?: 1.53)
                    }
                }
                Phase.SIT -> {
                    val k = ((t - phaseStart) / sitDuration).coerceIn(0.0, 1.0).toFloat()
                    posY = -seatDrop * k * k * (3f - 2f * k)
                    placeAvatar()
                    if (t - phaseStart > sitDuration - 0.12) {
                        phase = Phase.SEATED; phaseStart = t
                        play("sit_idle", 0.3f)
                        nextLineAt = t + FIRST_LINE_DELAY
                    }
                }
                Phase.SEATED -> {
                    if (speaking == null && t >= nextLineAt && order.isNotEmpty()) {
                        val id = order[lineIdx % order.size]; lineIdx++
                        val line = lines[id]
                        if (line != null && voice.play(id)) {
                            speaking = line
                            speakStart = t
                            speakReported = 0L
                            play("sit_talk", 0.45f)
                            Log.i(TAG, "say $id ${voice.describe()} '${line.text}'")
                        } else {
                            Log.w(TAG, "could not play $id")
                            nextLineAt = t + 5.0
                        }
                    }
                    val line = speaking
                    if (line != null) {
                        val ms = speechClockMs(line, t - speakStart).also { speakReported = it.toLong() }
                        val elapsed = t - speakStart
                        val finished = (elapsed > 0.4 && voice.isDone()) ||
                            ms > line.durationMs + 150 || elapsed * 1000 > line.durationMs + 2500
                        if (finished) {
                            Log.i(TAG, "done ${line.id} at ${ms.toInt()} ms (elapsed ${(elapsed * 1000).toInt()} ms)")
                            speaking = null
                            voice.stop()
                            play("sit_idle", 0.6f)
                            nextLineAt = t + if (lineIdx % order.size == 0) LOOP_PAUSE else LINE_PAUSE
                        }
                    }
                }
            }
            updateFace(t, dt, phase == Phase.SEATED, speaking, if (speaking != null) speakReported.toDouble() else 0.0)
        }
    }

    /** Audio clock in ms: the player's position when it reports one, otherwise wall time. */
    private fun speechClockMs(line: VoiceLine, wallSec: Double): Double {
        val wall = wallSec * 1000.0 - AUDIO_LATENCY_MS
        val pos = voice.positionMs(line.durationMs)
        if (pos > 0 && !loggedClock) { loggedClock = true; Log.i(TAG, "audio clock reports position ($pos ms at wall $wall ms)") }
        return if (pos > 0) pos else wall
    }
    private var loggedClock = false

    private fun updateFace(t: Double, dt: Double, seated: Boolean, line: VoiceLine?, ms: Double) {
        if (faces.isEmpty()) return
        java.util.Arrays.fill(targets, 0f)
        // blinks
        if (blinkStart < 0 && t >= nextBlinkAt) blinkStart = t
        var blink = 0f
        if (blinkStart >= 0) {
            val k = ((t - blinkStart) / BLINK_TIME).toFloat()
            if (k >= 1f) { blinkStart = -1.0; nextBlinkAt = t + 2.0 + Random.nextDouble() * 3.5 }
            else blink = if (k < 0.4f) k / 0.4f else 1f - (k - 0.4f) / 0.6f
        }
        targets[FaceShapes.SMILE_L] = if (seated) 0.18f else 0.08f
        targets[FaceShapes.SMILE_R] = targets[FaceShapes.SMILE_L]
        if (line != null && ms >= 0) {
            line.mouthTargets(ms, targets)
            targets[FaceShapes.BROW_UP] = 0.15f * line.envelope(ms)
        }
        val a = (1.0 - exp(-dt * MOUTH_SMOOTH)).toFloat()
        for (i in 0 until FaceShapes.COUNT) weights[i] += (targets[i] - weights[i]) * a
        weights[FaceShapes.BLINK_L] = blink
        weights[FaceShapes.BLINK_R] = blink
        val list = weights.toList()
        for (f in faces) {
            try { f.c.setBlendShapeWeights(if (f.pad.isEmpty()) list else list + f.pad) }
            catch (x: Throwable) { Log.e(TAG, "blend", x); faces.clear(); return }
        }
        if (line != null && t - lastFaceLog > 1.0) {
            lastFaceLog = t
            val top = (FaceShapes.FIRST_VISEME until FaceShapes.COUNT).maxByOrNull { weights[it] } ?: FaceShapes.JAW
            val back = runCatching { faces[0].c.getBlendShapeWeight(top) }.getOrNull()
            Log.i(TAG, "face ${line.id} @${ms.toInt()}ms ${FaceShapes.NAMES[top]}=${"%.2f".format(weights[top])} jaw=${"%.2f".format(weights[FaceShapes.JAW])} readback=$back")
        }
    }

    private fun lookAhead(seg0: Int, segT0: Float, dist: Float): P {
        var seg = seg0
        var segT = segT0
        var d = dist
        while (seg < path.size - 1) {
            val a = path[seg]; val b = path[seg + 1]
            val len = hypot(b.x - a.x, b.z - a.z)
            val left = (1f - segT) * len
            if (d <= left) {
                val k = segT + d / len
                return P(a.x + (b.x - a.x) * k, a.z + (b.z - a.z) * k)
            }
            d -= left; seg++; segT = 0f
        }
        return path.last()
    }

    private fun shortest(from: Float, to: Float): Float {
        var d = (to - from) % 360f
        if (d > 180f) d -= 360f
        if (d < -180f) d += 360f
        return d
    }

    private fun approachAngle(from: Float, to: Float, maxStep: Float): Float {
        val d = shortest(from, to)
        return if (abs(d) <= maxStep) from + d else from + maxStep * Math.signum(d)
    }

    fun dispose() {
        disposed = true
        try { current?.close() } catch (_: Throwable) {}
        clips.values.forEach { try { it.close() } catch (_: Throwable) {} }
        voice.release()
    }

    companion object {
        const val TAG = "LivingRoom"
        private const val IBL_PATH = "ibl.ktx"
        private const val IBL_EXPONENT = 8f

        /** Hallway -> through the left door -> along the couch front -> couch centre (sit point). */
        /** The designed room (vh_room.glb, built by tools/blender/vh_build.py). The avatar comes in from the
         *  kitchen on the viewer's left, between the armchair and the pouf, to the sectional 1.64 m ahead.
         *  Path checked clear by ray casts in the build. */
        private const val DESIGNED_ROOM = "vh_room.glb"
        private val DESIGNED_APPROACH = listOf(
            P(-5.2f, -0.2f), P(-3.6f, -0.25f), P(-2.4f, -1.35f), P(-1.15f, -1.35f), P(-0.7f, -1.5f),
        )
        /** Where the seated hips go on the sectional (its centre seat, facing the viewer). */
        private val DESIGNED_SIT = P(0f, -1.805f)
        /** Seat heights: the designed sectional and the simple room's couch. */
        private const val DESIGNED_SEAT = 0.40f
        private const val SIMPLE_SEAT = 0.46f

        /** Grandma: MPFB character (CC0) built by tools/blender/grandma_build.py and exported by
         *  grandma_export.py; her clips are Mixamo motion retargeted by avatar_clips.py (one shared
         *  0.40 m seat, feet planted, a shorter and slower stride: 0.90 m/s). */
        private val GRANDMA = Avatar("grandma.glb", seatHeight = 0.40f, walkSpeed = 0.896,
            mouth = Vector3(0f, 1.045f, -0.15f), sitBack = 0.378f)
        /** Tia: purchased model, never committed. Her sit pose expects a 0.46 m seat. */
        private val TIA = Avatar("tia.glb", seatHeight = 0.46f, walkSpeed = 0.69,
            mouth = Vector3(0f, 1.12f, 0.08f), sitBack = 0.165f)

        private val APPROACH = listOf(
            P(-3.9f, -1.0f), P(-2.6f, -1.0f), P(-1.3f, -1.62f), P(-0.45f, -1.9f),
        )
        private val SIMPLE_SIT = P(0f, -2.165f)
        private const val TURN_RATE = 150.0 // deg/s while walking
        private const val LOOK_AHEAD = 0.45f
        private const val TURN_TIME = 0.8
        private const val START_DELAY = 2.0
        private const val FIRST_LINE_DELAY = 1.2
        private const val LINE_PAUSE = 2.2
        private const val LOOP_PAUSE = 9.0
        private const val BLINK_TIME = 0.16
        private const val MOUTH_SMOOTH = 22.0
        private const val AUDIO_LATENCY_MS = 80.0
    }
}
