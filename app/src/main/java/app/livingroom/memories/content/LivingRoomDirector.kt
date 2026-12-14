package app.livingroom.memories.content

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.util.Log
import android.view.Choreographer
import com.pico.spatial.core.ecs.BlendShapeControllerComponent
import com.pico.spatial.core.ecs.CollisionComponent
import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.ImageBasedLightSource
import com.pico.spatial.core.ecs.InteractableComponent
import com.pico.spatial.core.ecs.LoadType
import com.pico.spatial.core.ecs.ObjectAudioComponent
import com.pico.spatial.core.ecs.StageEnvironmentLightingComponent
import com.pico.spatial.core.ecs.TransformComponent
import com.pico.spatial.core.ecs.animation.AnimationPlayConfig
import com.pico.spatial.core.ecs.animation.AnimationPlaybackController
import com.pico.spatial.core.ecs.animation.AnimationTransitionMode
import com.pico.spatial.core.ecs.resource.AnimationResource
import com.pico.spatial.core.ecs.resource.PhysicsMaterialResource
import com.pico.spatial.core.ecs.resource.ShapeResource
import com.pico.spatial.core.ecs.resource.TextureResource
import com.pico.spatial.core.math.EulerAngles
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import com.pico.spatial.tracking.hmd.HMDTrackingProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.exp
import kotlin.math.hypot
import kotlin.math.min
import kotlin.random.Random
import com.pico.spatial.core.ecs.System as EcsSystem

/**
 * Runs the scene: the avatar (grandma when bundled, else Tia) walks in from the kitchen, sits on the sofa
 * facing the user, blinks, looks at them, and says a few pre-recorded lines with lip-sync. Then she lives
 * by [Routine]: rests, gets up to look out of the window or potter in the kitchen, comes over to a user
 * who stands about, turns to one who comes close, and comes back to sit and talk. Her walks follow
 * [NavGrid] over the room's open floor.
 *
 * While the user talks with her ([GrandmaAgent], Talk on the pad) she stays with them and gives them her
 * attention; her brain can make her walk to a place, come over, sit, stand or look at something, using the
 * same moves as her routine. Her mouth follows her live voice ([LiveSpeech]).
 *
 * The room, the avatar and the tap targets all hang under one "world" entity. The user gets about by
 * tapping: a floor tile to stand there, the armchair to sit in it (see [Locomotion]); the world moves,
 * the headset stays inside PICO's safety circle. Positions below are in the room's own frame (vh_room.glb:
 * metres, +Y up, the armchair at the origin and the sofa 1.8 m toward -Z).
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
        /** Neck/head rig for looking at the viewer, or null if this model's clips key the head. */
        val look: LookRig? = null,
    )

    private val bundled = runCatching { context.assets.list("")?.toSet() }.getOrNull().orEmpty()
    private val avatar = if (GRANDMA.asset in bundled) GRANDMA else TIA
    /** Walk route: in from the kitchen, then the stop point in front of the seat for this avatar's sit-down. */
    private val path = APPROACH + P(SIT.x, SIT.z + avatar.sitBack)
    /** How far to lower the avatar while seated so her sit pose meets the sofa's seat. */
    private val seatDrop = avatar.seatHeight - SEAT_HEIGHT

    /** Something the user can tap: a floor tile to stand on, or the chair. */
    private sealed class Target {
        data class Tile(val x: Double, val z: Double) : Target()
        object Chair : Target() { override fun toString() = "Chair" }
    }
    private var world: Entity? = null
    private var worldPose = WorldPose()
    private var layout: RoomLayout? = null
    private val tapTargets = HashMap<Entity, Target>()
    private var userSeated = false
    private var placedFromHead = false
    /** The walk pad's state, shown by [WalkPad]. */
    val walkUi = WalkUi()
    /** Live conversation with her; started and ended from the pad. */
    private val agent = GrandmaAgent(context).also { a ->
        a.onAction = ::onAgentAction
        a.onChange = ::onTalkChange
    }
    /** Asks the system for the microphone (set by the view, which has the activity). */
    var askMic: (() -> Unit)? = null
    /** Scene time (s) of the current frame, for callbacks that arrive between frames. */
    private var now = 0.0
    /** When her live voice was last heard (scene time), for switching her talking clip. */
    private var liveVoiceAt = -10.0
    private var pad: Entity? = null
    private var padYaw = START_HEAD_YAW
    private var padChasing = false
    private var lastPadT = -1.0

    /** A face mesh and how many blend shapes it has (the app's shapes come first, in FaceShapes order),
     *  plus where its eyeLook shapes are (-1 when it has none). */
    private class Face(val c: BlendShapeControllerComponent, val n: Int, val eyeIdx: IntArray) {
        val out = FloatArray(maxOf(n, FaceShapes.COUNT))
    }

    private var avatarRoot: Entity? = null
    private var skeleton: Entity? = null
    private var voiceEntity: Entity? = null
    private val clips = HashMap<String, AnimationResource>()
    private val voice = VoicePlayer(context)
    private val faces = ArrayList<Face>()
    private var lines: Map<String, VoiceLine> = emptyMap()
    private var current: AnimationPlaybackController? = null
    private var headLook: HeadLook? = null
    private val hmd: HMDTrackingProvider? = runCatching { HMDTrackingProvider() }.getOrNull()
    private var hmdStarted = false
    private var lastViewerLog = -10.0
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
    /** Debug builds: start/end a conversation and type to her from adb (DebugTalk). */
    private val debugTalk = DebugTalk(context, { on -> if (on == null || on != agent.active) toggleTalk() }) { text -> agent.say(text) }

    /** Loads lighting, room, avatar and voice; returns the entities to add to the view. */
    suspend fun load(): List<Entity> {
        val out = ArrayList<Entity>()
        startHeadTracking()
        val w = Entity().also {
            it.setName("World")
            it.components.set(TransformComponent::class.java, TransformComponent(Vector3(0f), EulerAngles(0f, 0f, 0f), Vector3(1f)))
        }
        world = w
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
            if (ROOM !in bundled) Log.e(TAG, "$ROOM is not bundled: build it with tools/blender/vh_build.py")
            w.addChild(withContext(Dispatchers.IO) { Entity.load("asset://$ROOM") })
            Log.i(TAG, "room: $ROOM")
        } catch (t: Throwable) {
            Log.e(TAG, "$ROOM load failed", t)
        }
        layout = withContext(Dispatchers.IO) { RoomLayout.load(context, ROOM_LAYOUT) }
        Log.i(TAG, "layout: ${layout?.walk?.size ?: 0} walk tiles, chair=${layout?.chair}")
        layout?.let { l ->
            val g = NavGrid(l.walk)
            grid = g
            routine = Routine(SPOTS, sofaStop(), l.walk.map { XZ(it.first, it.second) })
            SPOTS.forEach { sp -> Log.i(TAG, "spot ${sp.name} at ${sp.stand} -> tile ${g.nearest(sp.stand)} yaw=${"%.0f".format(sp.yaw)}") }
        }
        makeTargets(w)
        // start seated in the armchair, facing grandma; refined from the real headset pose once it reports
        layout?.chair?.let { worldPose = Locomotion.sitIn(it, DEFAULT_HEAD, START_HEAD_YAW); userSeated = true }
        placeWorld()
        try {
            Log.i(TAG, "avatar: ${avatar.asset} seatDrop=$seatDrop")
            val t = withContext(Dispatchers.IO) { Entity.load("asset://${avatar.asset}") }
            setupAvatar(t)
            w.addChild(t)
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
        out += w
        return out
    }

    // ------------------------------------------------------------------ getting about
    /** Invisible tap boxes: one per walk tile (just above the floor) and one around the armchair. */
    private fun makeTargets(w: Entity) {
        val l = layout ?: return
        try {
            val mat = PhysicsMaterialResource()
            val tile = ShapeResource.createBox(Vector3(TILE_BOX, TILE_THICK, TILE_BOX))
            for ((x, z) in l.walk) {
                tapTargets[target(w, "walk", Vector3(x.toFloat(), TILE_THICK / 2, z.toFloat()), tile, mat)] = Target.Tile(x, z)
            }
            l.chair?.let { c ->
                val box = ShapeResource.createBox(Vector3(c.boxSize.x.toFloat(), c.boxSize.y.toFloat(), c.boxSize.z.toFloat()))
                tapTargets[target(w, "chair", Vector3(c.boxCenter.x.toFloat(), c.boxCenter.y.toFloat(), c.boxCenter.z.toFloat()), box, mat)] = Target.Chair
            }
            Log.i(TAG, "tap targets: ${tapTargets.size}")
        } catch (t: Throwable) {
            Log.e(TAG, "tap targets failed", t)
        }
    }

    private fun target(w: Entity, name: String, at: Vector3, shape: ShapeResource, mat: PhysicsMaterialResource): Entity =
        Entity().also { e ->
            e.setName(name)
            e.components.set(TransformComponent::class.java, TransformComponent(at, EulerAngles(0f, 0f, 0f), Vector3(1f)))
            e.components.set(InteractableComponent::class.java, InteractableComponent())
            e.components.set(CollisionComponent::class.java, CollisionComponent(collisionShape = listOf(shape), physicsMaterial = mat))
            w.addChild(e)
        }

    /** A tap from the view (main thread): step onto a tile or sit in the chair. */
    fun onTap(hit: Entity?, where: String) {
        val t = hit?.let { tapTargets[it] }
        Log.i(TAG, "tap ${hit?.getName()} -> $t at $where")
        if (t == null || disposed) return
        val head = headStage() ?: DEFAULT_HEAD
        if (t is Target.Tile && crowdsGrandma(t.x, t.z)) { walkUi.note = WalkUi.CLOSE; Log.i(TAG, "tap refused: too close to grandma"); return }
        walkUi.note = WalkUi.TIP
        worldPose = when (t) {
            is Target.Tile -> { userSeated = false; Locomotion.standAt(worldPose, head, t.x, t.z) }
            Target.Chair -> { userSeated = true; Locomotion.sitIn(layout?.chair ?: return, head, headYaw()) }
        }
        placeWorld()
        if (walkUi.seated != userSeated) agent.tell(if (userSeated) "The person sat down in the armchair." else "The person stood up and moved.")
        walkUi.seated = userSeated
        Log.i(TAG, "moved: ${if (userSeated) "seated" else "standing"} yaw=${"%.1f".format(worldPose.yawDeg)} offset=${worldPose.offset}")
    }

    /** A walk-pad button (main thread). */
    fun walk(cmd: WalkCmd) {
        val l = layout ?: return
        if (disposed) return
        val head = headStage() ?: DEFAULT_HEAD
        val yaw = headYaw()
        val next: WorldPose? = when (cmd) {
            WalkCmd.SIT -> l.chair?.let { Locomotion.sitIn(it, head, yaw) }
            WalkCmd.STAND -> Locomotion.standUp(worldPose, head, l.walk)
            else -> {
                if (userSeated) Locomotion.standUp(worldPose, head, l.walk)   // the first step gets you up
                else when (cmd) {
                    WalkCmd.AHEAD -> Locomotion.step(worldPose, head, yaw, STEP, 0.0, l.walk)
                    WalkCmd.BACK -> Locomotion.step(worldPose, head, yaw, -STEP, 0.0, l.walk)
                    WalkCmd.LEFT -> Locomotion.step(worldPose, head, yaw, 0.0, -STEP, l.walk)
                    else -> Locomotion.step(worldPose, head, yaw, 0.0, STEP, l.walk)
                }
            }
        }
        val crowding = next != null && cmd != WalkCmd.SIT && next.toWorld(head).let { crowdsGrandma(it.x, it.z) }
        if (next == null || crowding) {
            walkUi.note = if (crowding) WalkUi.CLOSE else WalkUi.BLOCKED
            Log.i(TAG, "walk $cmd blocked at ${worldPose.toWorld(head)}")
            return
        }
        worldPose = next
        userSeated = cmd == WalkCmd.SIT
        if (walkUi.seated != userSeated) agent.tell(if (userSeated) "The person sat down in the armchair." else "The person stood up.")
        walkUi.seated = userSeated
        walkUi.note = WalkUi.TIP
        placeWorld()
        Log.i(TAG, "walk $cmd -> room ${worldPose.toWorld(head)} seated=$userSeated")
    }

    /** Whether standing at room point (x, z) would put the user on top of grandma. */
    private fun crowdsGrandma(x: Double, z: Double) = hypot(x - posX, z - posZ) < PERSONAL_SPACE

    /** The walk pad's panel entity: kept in stage space near the user's hands. */
    fun attachPad(e: Entity) {
        pad = e
        placePad(0.0, 0.0)
    }

    /** Keeps the pad below and ahead of the head; it swings round only when the user has turned well away. */
    private fun placePad(t: Double, dt: Double) {
        val p = pad ?: return
        val head = headStage() ?: DEFAULT_HEAD
        val d = Locomotion.wrap(headYaw() - padYaw)
        if (abs(d) > PAD_FOLLOW_DEG) padChasing = true
        if (padChasing) {
            padYaw += Math.signum(d) * min(abs(d), PAD_TURN_RATE * dt)
            if (abs(d) < 2.0) padChasing = false
        }
        val f = Locomotion.facing(padYaw)
        val left = Locomotion.facing(padYaw + 90.0)
        val at = V3d(head.x, head.y - PAD_DROP, head.z) + f * PAD_AHEAD + left * PAD_LEFT
        // the panel's front (+Z) faces back at the user, tilted up toward the eyes
        val q = (Qd.axisAngle(V3d.UP, Math.toRadians(padYaw + 180.0)) * Qd.axisAngle(V3d(1.0, 0.0, 0.0), Math.toRadians(-PAD_TILT))).normalized()
        p.components[TransformComponent::class.java]?.apply {
            setPosition(Vector3(at.x.toFloat(), at.y.toFloat(), at.z.toFloat()))
            setQuaternion(Quat(q.x.toFloat(), q.y.toFloat(), q.z.toFloat(), q.w.toFloat()))
        }
        // near the edge of the play area the system starts fading the app out: say so on the pad
        if (t - lastPadT > 0.5) {
            lastPadT = t
            val off = hypot(head.x, head.z)
            val want = if (off > EDGE_WARN) WalkUi.EDGE else if (walkUi.note == WalkUi.EDGE) WalkUi.TIP else walkUi.note
            if (want != walkUi.note) { walkUi.note = want; Log.i(TAG, "play-area edge: off=${"%.2f".format(off)} m") }
        }
    }

    private fun placeWorld() {
        world?.components?.get(TransformComponent::class.java)?.apply {
            val o = worldPose.offset
            setPosition(Vector3(o.x.toFloat(), o.y.toFloat(), o.z.toFloat()))
            setEulerAngles(EulerAngles(0f, worldPose.yawDeg.toFloat(), 0f))
        }
    }

    /** Once the headset reports, re-seat the user from where their head really is. */
    private fun settleStart() {
        if (placedFromHead) return
        val head = headStage() ?: return
        placedFromHead = true
        val chair = layout?.chair
        if (userSeated && chair != null) {
            worldPose = Locomotion.sitIn(chair, head, headYaw())
            placeWorld()
        }
        Log.i(TAG, "start: head=$head seated=$userSeated pose=$worldPose")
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
        headLook = avatar.look?.let { HeadLook(it, root) }
        if (headLook != null) {
            HeadLook.active = headLook
            runCatching { EcsSystem.register(HeadPoseSystem::class.java) }
                .onFailure { Log.w(TAG, "head pose system not registered", it) }
        }
    }

    private fun startHeadTracking() {
        val p = hmd ?: run { Log.w(TAG, "no HMD tracking provider"); return }
        try {
            val r = p.start()
            hmdStarted = true
            Log.i(TAG, "HMD tracking start=$r state=${p.state} support=${p.supportState}")
        } catch (t: Throwable) {
            Log.w(TAG, "HMD tracking unavailable; she looks at the default eye point", t)
        }
    }

    private fun hmdPose() = if (hmdStarted) runCatching { hmd?.latestData?.hmdPose }.getOrNull() else null

    /** The headset's position in stage space, or null until it reports one. */
    private fun headStage(): V3d? {
        val p = hmdPose()?.position ?: return null
        return if (p.isFinite() && (p.x != 0f || p.y != 0f || p.z != 0f)) p.toV3d() else null
    }

    /** Which way the head faces (yaw about +Y, stage space); straight ahead (-Z) when unknown. */
    private fun headYaw(): Double {
        val q = hmdPose()?.rotation ?: return START_HEAD_YAW
        val f = Qd(q.w.toDouble(), q.x.toDouble(), q.y.toDouble(), q.z.toDouble()).normalized().rotate(V3d(0.0, 0.0, -1.0))
        return if (f.x * f.x + f.z * f.z > 1e-6) Locomotion.headYaw(f) else START_HEAD_YAW
    }

    /** The viewer's eyes in the room's frame: the headset when it is tracked, otherwise a seated eye. */
    private fun viewer(t: Double): V3d {
        val h = headStage()
        if (t - lastViewerLog > 5.0) {
            lastViewerLog = t
            Log.i(TAG, "viewer head=$h state=${hmd?.state} room=${h?.let { worldPose.toWorld(it) }} seated=$userSeated")
        }
        return worldPose.toWorld(h ?: DEFAULT_HEAD)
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
            if (n >= FaceShapes.COUNT) faces += Face(c, n, eyeIndices(c, n))
        }
        Log.i(TAG, "face meshes with blend shapes: ${faces.size} of ${meshes.size}")
    }

    /** Finds the eyeLook shapes by name: sets each to a marker weight and sees which index took it. */
    private fun eyeIndices(c: BlendShapeControllerComponent, n: Int): IntArray {
        val idx = IntArray(HeadLook.EYE_NAMES.size) { -1 }
        if (n <= FaceShapes.COUNT) return idx
        for ((k, name) in HeadLook.EYE_NAMES.withIndex()) {
            try {
                if (!c.setBlendShapeWeight(name, 0.5f)) continue
                val ws = c.getBlendShapeWeights()
                idx[k] = ws.indexOfFirst { abs(it - 0.5f) < 1e-4f }
                c.setBlendShapeWeight(name, 0f)
            } catch (_: Throwable) {}
        }
        Log.i(TAG, "eyeLook shape indices ${idx.toList()}")
        return idx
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

    // ------------------------------------------------------------------ talking with her
    /** Talk / End talk on the pad (main thread). */
    fun toggleTalk() {
        if (disposed) return
        if (agent.active) { agent.stop(); Log.i(TAG, "talk: ended by the user"); return }
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            walkUi.talkNote = WalkUi.MIC
            askMic?.invoke()
            Log.i(TAG, "talk: asking for the microphone")
            return
        }
        // she stops what she was up to and gives the user her attention
        if (act is Act.Say) { voice.stop(); speaking = null; if (pose == Pose.SEATED) play("sit_idle", 0.5f); act = null }
        if (act is Act.WalkTo && (act as Act.WalkTo).spot != null) command(emptyList()) else acts.removeAll { it is Act.Say }
        val room = roomState()
        Log.i(TAG, "talk: starting ($room)")
        agent.start(room)
    }

    private fun onTalkChange() {
        walkUi.talking = agent.active
        walkUi.talkNote = when (agent.state) {
            GrandmaAgent.State.CONNECTING -> WalkUi.CONNECTING
            GrandmaAgent.State.LISTENING -> WalkUi.LISTENING
            GrandmaAgent.State.SPEAKING -> WalkUi.SPEAKING
            GrandmaAgent.State.FAILED -> WalkUi.FAILED
            GrandmaAgent.State.OFF -> ""
        }
        walkUi.caption = agent.caption
        if (agent.active) walkUi.open = false
    }

    /** While talking and nothing else is planned: face the user and listen. */
    private fun attentive(): List<Act> {
        val off = abs(shortest(yawDeg, Math.toDegrees(atan2(user.x - posX, user.z - posZ)).toFloat()))
        return if (pose == Pose.STANDING && off > 25f) listOf(Act.FaceUser, Act.Linger(TALK_LINGER, Look.User))
        else listOf(Act.Linger(TALK_LINGER, Look.User))
    }

    /** One of her actions, asked for by her brain mid-conversation (main thread). Returns what happens, for her. */
    private fun onAgentAction(name: String, p: Map<String, Any>): String {
        val r = routine ?: return "You can't move just now."
        val s = situation(now)
        // where she will be once a sit-down or stand-up already under way finishes
        val seated = when (act) { Act.SitDown -> true; Act.StandUp -> false; else -> pose == Pose.SEATED }
        val up = if (seated) listOf(Act.StandUp) else emptyList()
        val plan: List<Act>
        val said: String
        when (name) {
            "walk_to" -> when (val place = p["place"]?.toString()) {
                "user" -> {
                    val come = r.comeTo(s.copy(pose = if (seated) Pose.SEATED else Pose.STANDING)) ?: return "There's no room to come closer to them just now."
                    plan = up + come; said = "You are walking over to them."
                }
                "sofa" -> {
                    if (seated) return "You are already on the sofa."
                    plan = r.home(); said = "You are walking back to the sofa to sit down."
                }
                else -> {
                    val spot = AGENT_PLACES[place]?.let { n -> SPOTS.firstOrNull { it.name == n } } ?: return "You don't know that place."
                    plan = up + r.visitPlan(spot, TALK_DWELL); said = "You are walking to the ${SPOT_LABEL[spot.name]}."
                }
            }
            "sit_down" -> {
                if (seated) return "You are already sitting."
                plan = r.home(); said = "You are going back to the sofa to sit down."
            }
            "stand_up" -> {
                if (!seated) return "You are already standing."
                plan = listOf(Act.StandUp, Act.FaceUser, Act.Linger(TALK_LINGER, Look.User)); said = "You are standing up."
            }
            "look_at" -> {
                val target = p["target"]?.toString() ?: "user"
                val spot = AGENT_PLACES[target]?.let { n -> SPOTS.firstOrNull { it.name == n } }
                if (target == "user" || spot == null) {
                    plan = if (seated) listOf(Act.Linger(TALK_LINGER, Look.User)) else listOf(Act.FaceUser, Act.Linger(TALK_LINGER, Look.User))
                    said = "You are looking at them."
                } else {
                    val yaw = Math.toDegrees(atan2(spot.look.x - posX, spot.look.z - posZ))
                    plan = (if (seated) emptyList() else listOf(Act.Turn(yaw))) + Act.Linger(LOOK_DWELL, Look.At(spot.look))
                    said = "You are looking at the ${SPOT_LABEL[spot.name]}."
                }
            }
            else -> return "You can't do that."
        }
        Log.i(TAG, "talk: she does $name $p -> $plan")
        command(plan)
        return said
    }

    /** Replaces what she is doing with [plan]; a sit-down or stand-up under way finishes first. */
    private fun command(plan: List<Act>) {
        acts.clear()
        acts += plan
        when (act) {
            is Act.WalkTo -> { play("stand_idle", 0.3f); poseSince = now; act = null }   // stops where she is
            is Act.Say -> { voice.stop(); speaking = null; if (pose == Pose.SEATED) play("sit_idle", 0.5f); act = null }
            Act.StandUp, Act.SitDown, null -> {}
            else -> act = null
        }
    }

    /** Where everyone is, for her at the start of a conversation. */
    private fun roomState(): String {
        val her = when {
            pose == Pose.SEATED -> "You are sitting on the sofa."
            spotName != null && spotName in SPOT_LABEL -> "You are standing by the ${SPOT_LABEL[spotName]}."
            else -> "You are standing in the living room."
        }
        val them = if (userSeated) "The person is sitting in the armchair across from the sofa."
        else "The person is standing in the room, about ${"%.0f".format(user.dist(here()).coerceAtLeast(1.0))} metres from you."
        return "$her $them"
    }

    // ------------------------------------------------------------------ main loop
    private suspend fun frame(): Long = suspendCancellableCoroutine { cont ->
        val cb = Choreographer.FrameCallback { t -> if (cont.isActive) cont.resume(t) }
        Choreographer.getInstance().postFrameCallback(cb)
        cont.invokeOnCancellation { Choreographer.getInstance().removeFrameCallback(cb) }
    }

    // ------------------------------------------------------------------ her routine
    private var grid: NavGrid? = null
    private var routine: Routine? = null
    private val acts = ArrayDeque<Act>()
    private var act: Act? = null
    private var actStart = 0.0
    private var actUserSeated = false
    private var pose = Pose.STANDING
    private var poseSince = 0.0
    private var spotName: String? = null
    private var visits = 0
    private var lastCameAt = -1000.0
    /** The walk in from the kitchen (checked clear in the room build), used once for her first walk. */
    private var entrance: List<P>? = path
    private var route: List<P> = path
    private var seg = 0
    private var segT = 0f
    private var turnFrom = 0f
    private var turnTo = 0f
    private var turnTime = TURN_TIME
    private var moveDuration = 1.5
    private var linesLeft = ArrayDeque<String>()
    private var lastRoundAt = Double.NEGATIVE_INFINITY
    private var user = XZ(0.0, 0.0)
    private var userAnchor = XZ(0.0, 0.0)
    private var userAnchorT = 0.0
    private var glanceUntil = -1.0
    private var nextGlanceAt = 0.0
    private var speaking: VoiceLine? = null
    private var speakStart = 0.0
    private var speakReported = 0L

    /** Runs the scene forever: she walks in, sits down, then lives by [Routine]. Call on the main thread. */
    suspend fun run() {
        if (avatarRoot == null) return
        val t0 = frame()
        var last = t0
        play("stand_idle", 0f)
        acts.clear()
        acts += listOf(Act.Linger(START_DELAY, Look.User), Act.WalkTo(sofaStop()), Act.Turn(Routine.SOFA_YAW), Act.SitDown)
        while (!disposed) {
            val now = frame()
            val dt = ((now - last) / 1e9).coerceIn(0.0, 0.1)
            last = now
            val t = (now - t0) / 1e9
            this.now = t
            if (faces.isEmpty() && faceSearchFrames < 120 && faceSearchFrames++ % 15 == 0) findFaces()
            settleStart()
            placePad(t, dt)
            val eye = viewer(t)
            trackUser(t, eye)
            if (act == null) nextAct(t)
            act?.let { step(it, t, dt) }
            liveBody(t)
            lookAndFace(t, dt, eye)
        }
    }

    private fun sofaStop() = XZ(path.last().x.toDouble(), path.last().z.toDouble())
    private fun here() = XZ(posX.toDouble(), posZ.toDouble())

    private fun trackUser(t: Double, eye: V3d) {
        user = XZ(eye.x, eye.z)
        if (user.dist(userAnchor) > USER_MOVED) { userAnchor = user; userAnchorT = t }
    }

    private fun situation(t: Double) = Situation(t, pose, here(), t - poseSince, spotName, visits,
        userSeated, user, t - userAnchorT, lastCameAt, linesLeft.toList())

    private fun nextAct(t: Double) {
        // in a conversation she doesn't wander off or recite her recorded lines: she stays with the user
        if (agent.active) acts.removeAll { it is Act.Say }
        if (acts.isEmpty()) {
            val plan = if (agent.active) attentive() else routine?.next(situation(t)) ?: listOf(Act.Linger(5.0, Look.User))
            Log.i(TAG, "plan @${"%.1f".format(t)}: $plan (${situation(t).let { "pose=${it.pose} at=${it.at} since=${"%.0f".format(it.since)} user=${it.user} seated=${it.userSeated}" }})")
            acts += plan
        }
        val a = acts.removeFirst()
        act = a; actStart = t; actUserSeated = userSeated
        begin(a, t)
    }

    private fun begin(a: Act, t: Double) {
        when (a) {
            Act.StandUp -> if (pose != Pose.SEATED) act = null else { play("stand_up", 0.25f, once = true); moveDuration = clipSeconds(1.5) }
            Act.SitDown -> { play("sit_down", 0.25f, once = true); moveDuration = clipSeconds(1.53) }
            is Act.WalkTo -> {
                val r = entrance?.also { entrance = null } ?: planRoute(a.to)
                if (r == null) {
                    Log.i(TAG, "no way to ${a.to} (user at $user); waiting")
                    acts.clear(); act = Act.Linger(2.5, Look.User); nextGlanceAt = t + 3.0
                    return
                }
                route = r; seg = 0; segT = 0f
                if (routeLength(r) < 0.05f) { arrive(a, t); return }
                play("walk", 0.35f)
                Log.i(TAG, "walk to ${a.spot ?: a.to}: ${r.joinToString(" ") { "(${"%.2f".format(it.x)},${"%.2f".format(it.z)})" }}")
            }
            is Act.Turn -> startTurn(a.yawDeg.toFloat())
            Act.FaceUser -> startTurn(Math.toDegrees(atan2(user.x - posX, user.z - posZ)).toFloat())
            is Act.Linger -> nextGlanceAt = t + 3.0 + Random.nextDouble() * 4.0
            is Act.Say -> {
                val line = lines[a.line]
                if (line != null && voice.play(a.line)) {
                    speaking = line; speakStart = t; speakReported = 0L
                    if (pose == Pose.SEATED) play("sit_talk", 0.45f)
                    Log.i(TAG, "say ${a.line} ${voice.describe()} '${line.text}'")
                } else {
                    Log.w(TAG, "could not play ${a.line}")
                    linesLeft.remove(a.line); act = null
                }
            }
        }
    }

    private fun step(a: Act, t: Double, dt: Double) {
        val el = t - actStart
        when (a) {
            Act.StandUp -> {
                val k = (el / moveDuration).coerceIn(0.0, 1.0).toFloat()
                posY = -seatDrop * (1f - k * k * (3f - 2f * k))
                placeAvatar()
                if (el > moveDuration - 0.12) {
                    pose = Pose.STANDING; poseSince = t; spotName = null
                    play("stand_idle", 0.3f); act = null
                }
            }
            Act.SitDown -> {
                val k = (el / moveDuration).coerceIn(0.0, 1.0).toFloat()
                posY = -seatDrop * k * k * (3f - 2f * k)
                placeAvatar()
                if (el > moveDuration - 0.12) {
                    pose = Pose.SEATED; poseSince = t; visits = 0; spotName = null
                    play("sit_idle", 0.3f)
                    if (linesLeft.isEmpty() && t - lastRoundAt >= ROUND_PAUSE) linesLeft = ArrayDeque(lines.keys.sorted())
                    acts.addFirst(Act.Linger(FIRST_LINE_DELAY, Look.User))
                    act = null
                }
            }
            is Act.WalkTo -> walkStep(a, t, dt)
            is Act.Turn, Act.FaceUser -> {
                val k = (el / turnTime).coerceIn(0.0, 1.0).toFloat()
                yawDeg = turnFrom + shortest(turnFrom, turnTo) * (k * k * (3 - 2 * k))
                placeAvatar()
                if (k >= 1f) act = null
            }
            is Act.Linger -> {
                val cut = el < a.seconds && interrupted(a, t)
                if (el >= a.seconds || cut) {
                    if (cut) { Log.i(TAG, "she notices the user (seated=$userSeated at $user)"); acts.clear() }
                    act = null
                }
            }
            is Act.Say -> sayStep(a, t)
        }
    }

    private fun walkStep(a: Act.WalkTo, t: Double, dt: Double) {
        var step = (avatar.walkSpeed * dt).toFloat()
        while (step > 0f && seg < route.size - 1) {
            val p = route[seg]; val q = route[seg + 1]
            val len = hypot(q.x - p.x, q.z - p.z).coerceAtLeast(1e-4f)
            val left = (1f - segT) * len
            if (step < left) { segT += step / len; step = 0f } else { step -= left; seg++; segT = 0f }
        }
        if (seg >= route.size - 1) { arrive(a, t); return }
        val p = route[seg]; val q = route[seg + 1]
        posX = p.x + (q.x - p.x) * segT
        posZ = p.z + (q.z - p.z) * segT
        val ahead = lookAhead(seg, segT, LOOK_AHEAD)
        if (hypot(ahead.x - posX, ahead.z - posZ) > 0.02f) {
            val want = Math.toDegrees(atan2((ahead.x - posX).toDouble(), (ahead.z - posZ).toDouble())).toFloat()
            yawDeg = approachAngle(yawDeg, want, (TURN_RATE * dt).toFloat())
        }
        placeAvatar()
    }

    private fun arrive(a: Act.WalkTo, t: Double) {
        posX = route.last().x; posZ = route.last().z
        placeAvatar()
        play("stand_idle", 0.3f)
        poseSince = t
        spotName = a.spot
        if (a.spot == Routine.COME) lastCameAt = t else if (a.spot != null) visits++
        Log.i(TAG, "arrived ${a.spot ?: "at ${a.to}"} visits=$visits")
        act = null
    }

    private fun startTurn(to: Float) {
        turnFrom = yawDeg; turnTo = to
        val d = abs(shortest(yawDeg, to))
        turnTime = maxOf(0.3, TURN_TIME * d / 120.0)
        if (d < 2f) act = null
    }

    private fun sayStep(a: Act.Say, t: Double) {
        val line = speaking ?: run { act = null; return }
        val ms = speechClockMs(line, t - speakStart).also { speakReported = it.toLong() }
        val elapsed = t - speakStart
        val finished = (elapsed > 0.4 && voice.isDone()) || ms > line.durationMs + 150 || elapsed * 1000 > line.durationMs + 2500
        if (!finished) return
        Log.i(TAG, "done ${line.id} at ${ms.toInt()} ms (elapsed ${(elapsed * 1000).toInt()} ms)")
        speaking = null
        voice.stop()
        if (pose == Pose.SEATED) play("sit_idle", 0.6f)
        linesLeft.remove(a.line)
        if (linesLeft.isEmpty()) lastRoundAt = t
        act = null
    }

    /** Whether something the user did should cut her lingering short and make her think again. */
    private fun interrupted(a: Act.Linger, t: Double): Boolean {
        if (agent.active) return false   // in a conversation, her brain decides when she moves
        if (userSeated != actUserSeated) return true
        if (userSeated) return false
        val d = user.dist(here())
        if (pose == Pose.STANDING && a.look != Look.User && d < Routine.NEAR) return true
        val stillAt = userAnchorT + Routine.COME_AFTER
        return t >= stillAt && stillAt > actStart && d > Routine.COME_FROM && t - lastCameAt > Routine.COME_EVERY
    }

    /** A walk over open floor that keeps clear of a standing user, or null when there is none. */
    private fun planRoute(to: XZ): List<P>? {
        val g = grid ?: return listOf(P(posX, posZ), P(to.x.toFloat(), to.z.toFloat()))
        val u = user
        val seated = userSeated
        val keepOff: Blocked = { x, z -> !seated && hypot(x - u.x, z - u.z) < USER_AVOID }
        return g.path(here(), to, keepOff)?.map { P(it.x.toFloat(), it.z.toFloat()) }
    }

    private fun routeLength(r: List<P>) = (0 until r.size - 1).sumOf { hypot(r[it + 1].x - r[it].x, r[it + 1].z - r[it].z).toDouble() }.toFloat()

    private fun clipSeconds(fallback: Double) = current?.getDuration()?.toDouble()?.takeIf { it > 0.1 } ?: fallback

    private fun lookAndFace(t: Double, dt: Double, eye: V3d) {
        val sp = speaking
        val look = headLook
        val nowNs = System.nanoTime()
        val live = if (sp == null && agent.active) agent.speech else null
        if (look != null) {
            val (target, w) = gaze(t, eye)
            val env = if (sp != null) sp.envelope(speakReported.toDouble()).toDouble() else live?.loudness(nowNs)?.toDouble() ?: 0.0
            val talking = sp != null || (live != null && t - liveVoiceAt < 0.6)
            val listening = (act as? Act.Linger)?.look == Look.User
            look.update(t, dt, target, V3d(posX.toDouble(), posY.toDouble(), posZ.toDouble()), yawDeg.toDouble(),
                w, talking, env, listening)
            look.apply()
        }
        updateFace(t, dt, pose == Pose.SEATED, sp, if (sp != null) speakReported.toDouble() else 0.0, live, nowNs)
    }

    /** Seated, she uses her talking clip while her live voice is going and settles back when it stops. */
    private fun liveBody(t: Double) {
        if (!agent.active) {
            if (currentClip == "sit_talk" && speaking == null && pose == Pose.SEATED && (act == null || act is Act.Linger)) play("sit_idle", 0.6f)
            return
        }
        if (agent.state == GrandmaAgent.State.SPEAKING || agent.speech.loudness(System.nanoTime()) > 0.05f) liveVoiceAt = t
        if (pose != Pose.SEATED || speaking != null || !(act == null || act is Act.Linger)) return
        val voice = t - liveVoiceAt < 1.0
        if (voice && currentClip == "sit_idle") play("sit_talk", 0.45f)
        else if (!voice && currentClip == "sit_talk") play("sit_idle", 0.6f)
    }

    /** Where she looks and how strongly: at the user, where she is going, or what she came to see. */
    private fun gaze(t: Double, eye: V3d): Pair<V3d, Double> = when (val a = act) {
        is Act.WalkTo -> if (user.dist(here()) < 2.5) eye to 0.7 else lookAhead(seg, segT, 1.5f).let { V3d(it.x.toDouble(), 1.45, it.z.toDouble()) } to 0.5
        Act.StandUp, Act.SitDown -> eye to 0.3
        is Act.Linger -> when (val l = a.look) {
            Look.User -> eye to 1.0
            is Look.At -> {
                if (t >= nextGlanceAt) { glanceUntil = t + GLANCE_TIME; nextGlanceAt = t + 7.0 + Random.nextDouble() * 4.0 }
                if (t < glanceUntil) eye to 0.8 else l.p to 0.9
            }
        }
        else -> eye to 0.9
    }

    /** Audio clock in ms: the player's position when it reports one, otherwise wall time. */
    private fun speechClockMs(line: VoiceLine, wallSec: Double): Double {
        val wall = wallSec * 1000.0 - AUDIO_LATENCY_MS
        val pos = voice.positionMs(line.durationMs)
        if (pos > 0 && !loggedClock) { loggedClock = true; Log.i(TAG, "audio clock reports position ($pos ms at wall $wall ms)") }
        return if (pos > 0) pos else wall
    }
    private var loggedClock = false

    private fun updateFace(t: Double, dt: Double, seated: Boolean, line: VoiceLine?, ms: Double, live: LiveSpeech?, nowNs: Long) {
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
        } else if (live != null) {
            targets[FaceShapes.BROW_UP] = 0.15f * live.mouthTargets(nowNs, targets)
        }
        val a = (1.0 - exp(-dt * MOUTH_SMOOTH)).toFloat()
        for (i in 0 until FaceShapes.COUNT) weights[i] += (targets[i] - weights[i]) * a
        weights[FaceShapes.BLINK_L] = blink
        weights[FaceShapes.BLINK_R] = blink
        val eyes = headLook?.eyes
        for (f in faces) {
            System.arraycopy(weights, 0, f.out, 0, FaceShapes.COUNT)
            if (eyes != null) for (k in eyes.indices) { val i = f.eyeIdx[k]; if (i >= 0 && i < f.out.size) f.out[i] = eyes[k] }
            try { f.c.setBlendShapeWeights(f.out.toList()) }
            catch (x: Throwable) { Log.e(TAG, "blend", x); faces.clear(); return }
        }
        if (line == null && live != null && t - lastFaceLog > 1.0 && live.loudness(nowNs) > 0.02f) {
            lastFaceLog = t
            val top = (FaceShapes.FIRST_VISEME until FaceShapes.COUNT).maxByOrNull { weights[it] } ?: FaceShapes.JAW
            Log.i(TAG, "face live loud=${"%.2f".format(live.loudness(nowNs))} viseme=${live.visemeAt(nowNs)} ${FaceShapes.NAMES[top]}=${"%.2f".format(weights[top])} jaw=${"%.2f".format(weights[FaceShapes.JAW])}")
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
        while (seg < route.size - 1) {
            val a = route[seg]; val b = route[seg + 1]
            val len = hypot(b.x - a.x, b.z - a.z).coerceAtLeast(1e-4f)
            val left = (1f - segT) * len
            if (d <= left) {
                val k = segT + d / len
                return P(a.x + (b.x - a.x) * k, a.z + (b.z - a.z) * k)
            }
            d -= left; seg++; segT = 0f
        }
        return route.last()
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
        debugTalk.dispose()
        agent.dispose()
        if (HeadLook.active === headLook) HeadLook.active = null
        runCatching { EcsSystem.unregister(HeadPoseSystem::class.java) }
        if (hmdStarted) runCatching { hmd?.stop() }
        try { current?.close() } catch (_: Throwable) {}
        clips.values.forEach { try { it.close() } catch (_: Throwable) {} }
        voice.release()
    }

    companion object {
        const val TAG = "LivingRoom"
        private const val IBL_PATH = "ibl.ktx"
        private const val IBL_EXPONENT = 8f

        /** The living room the user supplied (a third-party model: never committed), built by
         *  tools/blender/vh_build.py, and what that build measured (walk tiles, the armchair). */
        private const val ROOM = "vh_room.glb"
        private const val ROOM_LAYOUT = "vh_room.json"
        /** The avatar comes in from the kitchen on the user's left, past the pouf, to the sectional
         *  1.8 m ahead. Path checked clear by ray casts in the build. */
        private val APPROACH = listOf(
            P(-5.2f, -0.2f), P(-3.6f, -0.25f), P(-2.4f, -1.35f), P(-1.15f, -1.35f), P(-0.7f, -1.5f),
        )
        /** Where the seated hips go on the sectional (its centre seat, facing the armchair). */
        private val SIT = P(0f, -1.805f)
        private const val SEAT_HEIGHT = 0.40f

        /** Where the headset is assumed to be (stage space) before it reports: standing at the start point,
         *  looking straight ahead (-Z, yaw 180). */
        private val DEFAULT_HEAD = V3d(0.0, 1.65, 0.0)
        private const val START_HEAD_YAW = 180.0
        /** Walk-pad step (m), and where the pad sits relative to the head (m, degrees). */
        private const val STEP = 0.5
        private const val PAD_AHEAD = 0.62
        private const val PAD_DROP = 0.15
        private const val PAD_LEFT = 0.17
        private const val PAD_TILT = 20.0
        private const val PAD_FOLLOW_DEG = 40.0
        private const val PAD_TURN_RATE = 150.0
        /** How far (m) the headset may stray from where the app started before the pad warns about the play area. */
        private const val EDGE_WARN = 0.55
        /** How close (m, horizontally) the user may stand to grandma's root; seated, her knees reach ~0.45 m forward. */
        private const val PERSONAL_SPACE = 0.7
        /** Walk-tile tap boxes: a little under the 0.5 m spacing, and thin. */
        private const val TILE_BOX = 0.46f
        private const val TILE_THICK = 0.04f

        /** Grandma: MPFB character (CC0) built by tools/blender/grandma_build.py and exported by
         *  grandma_export.py; her clips are Mixamo motion retargeted by avatar_clips.py (one shared
         *  0.40 m seat, feet planted, a shorter and slower stride: 0.90 m/s). */
        private val GRANDMA = Avatar("grandma.glb", seatHeight = 0.40f, walkSpeed = 0.896,
            mouth = Vector3(0f, 1.045f, -0.15f), sitBack = 0.378f, look = GRANDMA_LOOK)
        /** Tia: purchased model, never committed. Her sit pose expects a 0.46 m seat. */
        private val TIA = Avatar("tia.glb", seatHeight = 0.46f, walkSpeed = 0.69,
            mouth = Vector3(0f, 1.12f, 0.08f), sitBack = 0.165f)

        private const val TURN_RATE = 150.0 // deg/s while walking
        private const val LOOK_AHEAD = 0.45f
        private const val TURN_TIME = 0.8
        private const val START_DELAY = 2.0
        private const val FIRST_LINE_DELAY = 1.2
        /** Seconds before she tells the same memories again in a later sitting. */
        private const val ROUND_PAUSE = 150.0
        /** How far (m) the user must move to count as moving; how wide a berth (m) she gives a standing user. */
        private const val USER_MOVED = 0.35
        private const val USER_AVOID = 0.55
        private const val GLANCE_TIME = 1.6
        /** Places she likes to go in vh_room (room frame), picked from renders of what she sees from each. */
        private val SPOTS = listOf(
            Spot("window", XZ(-2.0, -2.5), V3d(-1.2, 1.5, -5.1)),
            Spot("dining", XZ(-3.0, -2.5), V3d(-2.4, 0.78, -3.6)),
            Spot("island", XZ(-3.5, -1.0), V3d(-4.3, 0.95, -1.3)),
            Spot("sink", XZ(-5.5, -1.5), V3d(-6.3, 1.0, -1.5)),
        )
        /** The places her brain can name (tools/agent/make_agent.py), as [SPOTS], and how to say them. */
        private val AGENT_PLACES = mapOf("window" to "window", "dining_table" to "dining", "kitchen_island" to "island", "sink" to "sink")
        private val SPOT_LABEL = mapOf("window" to "window", "dining" to "dining table", "island" to "kitchen island", "sink" to "kitchen sink")
        /** In a conversation: how long (s) she listens before checking she still faces the user; how long she
         *  stays looking at a place she was asked to go to or look at. */
        private const val TALK_LINGER = 4.0
        private const val TALK_DWELL = 20.0
        private const val LOOK_DWELL = 6.0
        private const val BLINK_TIME = 0.16
        private const val MOUTH_SMOOTH = 22.0
        private const val AUDIO_LATENCY_MS = 80.0
    }
}
