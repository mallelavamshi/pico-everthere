package app.livingroom.memories.content

import android.os.Looper
import android.util.Log
import com.pico.spatial.core.ecs.Entity
import com.pico.spatial.core.ecs.SceneUpdateContext
import com.pico.spatial.core.ecs.SkeletonPoseComponent
import com.pico.spatial.core.math.Quat
import com.pico.spatial.core.math.Vector3
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.sin
import kotlin.random.Random
import com.pico.spatial.core.ecs.System as EcsSystem

internal fun Vector3.toV3d() = V3d(x.toDouble(), y.toDouble(), z.toDouble())

/**
 * Makes the avatar look at the viewer: her neck and head turn toward the headset (within human limits)
 * and her eyes do the rest through the eyeLook blend shapes, with small saccades. While she talks her
 * head nods with the speech and drifts a little; when she listens she tilts it slightly.
 *
 * Her clips do not key the neck or head (tools/blender/glb_strip_channels.py), so the pose written here
 * is not overwritten by animation. Angles are degrees; yaw > 0 turns toward her left, pitch > 0 looks up.
 */
internal class HeadLook(private val rig: LookRig, private val root: Entity) {

    /** Weights for [EYE_NAMES], for the face meshes. */
    val eyes = FloatArray(EYE_NAMES.size)

    private var poses: List<SkeletonPoseComponent> = emptyList()
    private var source: SkeletonPoseComponent? = null
    private var modelSpace = false
    private var initTries = 0
    private var failed = false

    // look-at, relative to where her head would face with the neck and head at rest
    private var weight = 0.0
    private var yaw = 0.0; private var yawVel = 0.0
    private var pitch = 0.0; private var pitchVel = 0.0
    private var eyeYaw = 0.0; private var eyePitch = 0.0
    // life: saccades, glances away, speech nods, drift, attentive tilt
    private var saccYaw = 0.0; private var saccPitch = 0.0; private var nextSaccade = 0.5
    private var avertYaw = 0.0; private var avertPitch = 0.0; private var avertUntil = -1.0
    private var avertTargetYaw = 0.0; private var avertTargetPitch = 0.0; private var nextGlance = 8.0
    private var wasSpeaking = false
    private var envSlow = 0.0
    private var nod = 0.0
    private var tilt = 0.0
    private var lifeYaw = 0.0; private var lifePitch = 0.0; private var lifeRoll = 0.0
    private var lastLog = -10.0
    private var lastTarget = V3d(0.0, 0.0, 0.0)
    private var lastRawYaw = 0.0
    private var lastRawPitch = 0.0
    private var sharedChecked = false

    /**
     * Advances the look by [dt] seconds. [viewer] is the headset position in stage space; [pos]/[yawDeg]
     * place the avatar; [lookWeight] (0..1) says how much she should look at the viewer right now.
     */
    @Synchronized
    fun update(t: Double, dt: Double, viewer: V3d, pos: V3d, yawDeg: Double, lookWeight: Double,
               speaking: Boolean, envelope: Double, listening: Boolean) {
        if (!ready()) return
        val chest = chestPose() ?: return
        val target = LookMath.toModel(viewer, pos, yawDeg)
        lastTarget = target
        val aim = LookMath.aim(rig, chest.first, chest.second, target)
        val rawYaw = aim.yaw
        val rawPitch = aim.pitch
        val eyePos = aim.eye
        lastRawYaw = rawYaw; lastRawPitch = rawPitch

        // she stops trying when the viewer is well behind her
        val reachable = abs(rawYaw) < GIVE_UP_YAW
        val wTarget = if (reachable) lookWeight.coerceIn(0.0, 1.0) else 0.0
        weight += (wTarget - weight) * (1 - exp(-dt * WEIGHT_RATE))

        // glance away as she starts a line, and now and then while listening
        if (speaking && !wasSpeaking && Random.nextDouble() < 0.65) startGlance(t, 9.0, 15.0, 0.7, 1.3)
        if (!speaking && listening && t >= nextGlance) startGlance(t, 4.0, 8.0, 0.45, 0.8)
        wasSpeaking = speaking
        if (t > avertUntil) { avertTargetYaw = 0.0; avertTargetPitch = 0.0 }
        val ka = 1 - exp(-dt * 7.0)
        avertYaw += (avertTargetYaw - avertYaw) * ka
        avertPitch += (avertTargetPitch - avertPitch) * ka

        // head follows the target with a critically damped spring (eyes lead, see below)
        val tYaw = weight * (rawYaw + avertYaw * 0.5).coerceIn(-MAX_YAW, MAX_YAW)
        val tPitch = weight * (rawPitch + avertPitch * 0.5).coerceIn(MIN_PITCH, MAX_PITCH)
        val (y1, yv1) = spring(yaw, yawVel, tYaw, HEAD_OMEGA, dt); yaw = y1; yawVel = yv1
        val (p1, pv1) = spring(pitch, pitchVel, tPitch, HEAD_OMEGA, dt); pitch = p1; pitchVel = pv1

        // life on top of the look
        val env = envelope.coerceIn(0.0, 1.0)
        envSlow += (env - envSlow) * (1 - exp(-dt / 0.35))
        val nodTarget = if (speaking) -NOD_DEG * (env - envSlow).coerceIn(-0.4, 1.0) else 0.0
        nod += (nodTarget - nod) * (1 - exp(-dt * 12.0))
        val amp = if (speaking) 1.0 else 0.4
        lifeYaw = amp * (2.2 * sin(2 * PI * 0.23 * t + 0.7) + 1.0 * sin(2 * PI * 0.51 * t + 2.1))
        lifePitch = amp * (1.1 * sin(2 * PI * 0.37 * t + 1.3)) + nod
        val tiltTarget = if (listening && !speaking) LISTEN_TILT else 0.0
        tilt += (tiltTarget - tilt) * (1 - exp(-dt * 1.5))
        lifeRoll = amp * 1.6 * sin(2 * PI * 0.19 * t + 0.4) + tilt

        // eyes: whatever the head has not covered yet, plus saccades
        if (t >= nextSaccade) {
            nextSaccade = t + 0.6 + Random.nextDouble() * 1.9
            saccYaw = (Random.nextDouble() * 2 - 1) * 1.6
            saccPitch = (Random.nextDouble() * 2 - 1) * 1.0
        }
        val headYaw = yaw + lifeYaw
        val headPitch = pitch + lifePitch
        val wantEyeYaw = weight * (rawYaw + avertYaw - headYaw) + saccYaw
        val wantEyePitch = weight * (rawPitch + avertPitch - headPitch) + saccPitch
        val ke = 1 - exp(-dt * EYE_OMEGA)
        eyeYaw += (wantEyeYaw.coerceIn(-EYE_YAW, EYE_YAW) - eyeYaw) * ke
        eyePitch += (wantEyePitch.coerceIn(-EYE_DOWN, EYE_UP) - eyePitch) * ke
        java.util.Arrays.fill(eyes, 0f)
        val h = (abs(eyeYaw) / EYE_YAW).toFloat().coerceIn(0f, 1f)
        if (eyeYaw > 0) { eyes[OUT_L] = h; eyes[IN_R] = h } else { eyes[IN_L] = h; eyes[OUT_R] = h }
        if (eyePitch > 0) { val v = (eyePitch / EYE_UP).toFloat().coerceIn(0f, 1f); eyes[UP_L] = v; eyes[UP_R] = v }
        else { val v = (-eyePitch / EYE_DOWN).toFloat().coerceIn(0f, 1f); eyes[DOWN_L] = v; eyes[DOWN_R] = v }

        if (t - lastLog > 2.0) {
            lastLog = t
            Log.i(TAG, "look w=${f(weight)} raw=(${f(rawYaw)},${f(rawPitch)}) head=(${f(headYaw)},${f(headPitch)},${f(lifeRoll)}) " +
                "eyes=(${f(eyeYaw)},${f(eyePitch)}) viewer=${fv(viewer)} target=${fv(target)} eye=${fv(eyePos)} thread=${Thread.currentThread().name}")
        }
    }

    /** Writes the neck and head pose for the current angles. Safe to call more than once per frame. */
    @Synchronized
    fun apply() {
        if (!ready()) return
        val chest = chestPose() ?: return
        val pose = LookMath.solve(rig, chest.first, yaw + lifeYaw, pitch + lifePitch, lifeRoll)
        val nq = (if (modelSpace) pose.neckModel else pose.neckLocal).toSdk()
        val hq = (if (modelSpace) pose.headModel else pose.headLocal).toSdk()
        for (p in poses) {
            try {
                p.setJointRotation(rig.neck, nq)
                p.setJointRotation(rig.head, hq)
            } catch (x: Throwable) {
                Log.e(TAG, "look: joint write failed", x); failed = true; return
            }
        }
        if (!sharedChecked && poses.size > 1) {
            sharedChecked = true
            val back = runCatching { poses[1].getJointTransform(rig.head)?.quaternion }.getOrNull()
            Log.i(TAG, "look: wrote head=$hq; mesh 1 reads back $back")
        }
    }

    /** Called by [HeadPoseSystem] each ECS update: writes the pose again on the main thread. */
    fun applyFromSystem() {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            if (!loggedSystemThread) { loggedSystemThread = true; Log.i(TAG, "look: ECS update on ${Thread.currentThread().name}; not writing from it") }
            return
        }
        if (!loggedSystemThread) { loggedSystemThread = true; Log.i(TAG, "look: ECS update on the main thread") }
        apply()
    }
    private var loggedSystemThread = false

    private fun startGlance(t: Double, minDeg: Double, maxDeg: Double, minS: Double, maxS: Double) {
        val side = if (Random.nextBoolean()) 1.0 else -1.0
        avertTargetYaw = side * (minDeg + Random.nextDouble() * (maxDeg - minDeg))
        avertTargetPitch = 2.0 + Random.nextDouble() * 4.0
        avertUntil = t + minS + Random.nextDouble() * (maxS - minS)
        nextGlance = t + 7.0 + Random.nextDouble() * 7.0
    }

    private fun spring(x: Double, v: Double, target: Double, omega: Double, dt: Double): Pair<Double, Double> {
        var vel = v + (omega * omega * (target - x) - 2 * omega * v) * dt
        vel = vel.coerceIn(-MAX_SPEED, MAX_SPEED)
        return Pair(x + vel * dt, vel)
    }

    /** Model-space rotation and position of the chest joint, from the joints the clips animate. */
    private fun chestPose(): Pair<Qd, V3d>? {
        val src = source ?: return null
        if (modelSpace) {
            val tr = src.getJointTransform(rig.chest.last()) ?: return null
            return Pair(tr.quaternion.toQd().normalized(), tr.position.toV3d())
        }
        var q = Qd.IDENTITY
        var p = V3d(0.0, 0.0, 0.0)
        for (name in rig.chest) {
            val tr = src.getJointTransform(name) ?: return null
            p += q.rotate(tr.position.toV3d())
            q = (q * tr.quaternion.toQd()).normalized()
        }
        return Pair(q, p)
    }

    /** Attaches pose components to every skinned mesh (they may not be ready on the first frames). */
    private fun ready(): Boolean {
        if (failed) return false
        if (source != null) return true
        if (initTries++ % 15 != 0 || initTries > 15 * 20) return false
        val list = ArrayList<SkeletonPoseComponent>()
        var bodyIdx = 0
        for (m in root.findSkinnedMeshEntity(true)) {
            val pc = m.components[SkeletonPoseComponent::class.java] ?: SkeletonPoseComponent().also {
                m.components.set(SkeletonPoseComponent::class.java, it)
            }
            if (pc.getJointCount() <= 0) continue
            if (m.getName().contains("body", ignoreCase = true)) bodyIdx = list.size
            list += pc
        }
        if (list.isEmpty()) { Log.i(TAG, "look: no skeleton pose yet (try $initTries)"); return false }
        val src = list[bodyIdx]
        val names = src.getJointNames()
        val need = rig.chest + rig.neck + rig.head
        val missing = need.filter { it !in names }
        if (missing.isNotEmpty()) {
            Log.w(TAG, "look: joints missing $missing (have ${names.take(8)}...); head look off")
            failed = true; return false
        }
        val headPos = src.getJointTransform(rig.head)?.position?.toV3d()
        modelSpace = (headPos?.length() ?: 0.0) > 0.5
        val neckQ = src.getJointTransform(rig.neck)?.quaternion
        Log.i(TAG, "look: ${list.size} skinned meshes, ${src.getJointCount()} joints; head joint t=$headPos " +
            "(${if (modelSpace) "model" else "local"} space); neck q=$neckQ (rest ${rig.neckRest})")
        poses = list
        source = src
        return true
    }

    private fun Qd.toSdk() = Quat(x.toFloat(), y.toFloat(), z.toFloat(), w.toFloat())
    private fun Quat.toQd() = Qd(w.toDouble(), x.toDouble(), y.toDouble(), z.toDouble())
    private fun f(v: Double) = "%.1f".format(v)
    private fun fv(v: V3d) = "(%.2f,%.2f,%.2f)".format(v.x, v.y, v.z)

    companion object {
        private const val TAG = LivingRoomDirector.TAG
        /** The eyeLook shapes, in the order of [eyes]. */
        val EYE_NAMES = listOf(
            "eyeLookUpLeft", "eyeLookUpRight", "eyeLookDownLeft", "eyeLookDownRight",
            "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
        )
        private const val UP_L = 0; private const val UP_R = 1
        private const val DOWN_L = 2; private const val DOWN_R = 3
        private const val IN_L = 4; private const val IN_R = 5
        private const val OUT_L = 6; private const val OUT_R = 7

        private const val MAX_YAW = 70.0
        private const val MIN_PITCH = -35.0
        private const val MAX_PITCH = 28.0
        private const val GIVE_UP_YAW = 120.0
        private const val HEAD_OMEGA = 7.0     // rad/s: settles in about half a second
        private const val MAX_SPEED = 240.0    // deg/s
        private const val WEIGHT_RATE = 2.5
        private const val EYE_OMEGA = 30.0
        /** Eye angles at which the eyeLook shapes reach 1 (measured on her eye mesh). */
        private const val EYE_YAW = 30.0
        private const val EYE_UP = 15.0
        private const val EYE_DOWN = 20.0
        private const val NOD_DEG = 5.0
        private const val LISTEN_TILT = 4.0

        /** The look the ECS system writes each update (set by the director). */
        @Volatile var active: HeadLook? = null
    }
}

/** Re-applies the head pose at the ECS update, in case the engine's frame runs after the director's. */
class HeadPoseSystem : EcsSystem() {
    override fun update(context: SceneUpdateContext) {
        HeadLook.active?.applyFromSystem()
    }
}
