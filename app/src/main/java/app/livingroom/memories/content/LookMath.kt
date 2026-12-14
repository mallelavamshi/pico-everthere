package app.livingroom.memories.content

import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.sqrt

// Look-at maths for HeadLook, kept free of SDK types so unit tests can run it on the JVM.
// Model space is the avatar's own: +Y up, +Z her front, +X her left. Angles are degrees;
// yaw > 0 turns toward her left, pitch > 0 looks up.

/** A small double-precision vector, for the look-at maths. */
internal data class V3d(val x: Double, val y: Double, val z: Double) {
    operator fun plus(o: V3d) = V3d(x + o.x, y + o.y, z + o.z)
    operator fun minus(o: V3d) = V3d(x - o.x, y - o.y, z - o.z)
    operator fun times(s: Double) = V3d(x * s, y * s, z * s)
    infix fun dot(o: V3d) = x * o.x + y * o.y + z * o.z
    infix fun cross(o: V3d) = V3d(y * o.z - z * o.y, z * o.x - x * o.z, x * o.y - y * o.x)
    fun length() = sqrt(this dot this)
    fun normalized(): V3d { val l = length(); return if (l > 1e-9) this * (1.0 / l) else this }

    companion object {
        val UP = V3d(0.0, 1.0, 0.0)
    }
}

/** A unit quaternion (w, x, y, z); `a * b` applies b first, then a. */
internal data class Qd(val w: Double, val x: Double, val y: Double, val z: Double) {
    operator fun times(q: Qd) = Qd(
        w * q.w - x * q.x - y * q.y - z * q.z,
        w * q.x + x * q.w + y * q.z - z * q.y,
        w * q.y - x * q.z + y * q.w + z * q.x,
        w * q.z + x * q.y - y * q.x + z * q.w,
    )
    fun conj() = Qd(w, -x, -y, -z)
    fun rotate(v: V3d): V3d {
        val u = V3d(x, y, z)
        val t = (u cross v) * 2.0
        return v + t * w + (u cross t)
    }
    fun normalized(): Qd { val l = sqrt(w * w + x * x + y * y + z * z); return Qd(w / l, x / l, y / l, z / l) }

    companion object {
        val IDENTITY = Qd(1.0, 0.0, 0.0, 0.0)
        fun axisAngle(axis: V3d, rad: Double): Qd {
            val a = axis.normalized(); val s = sin(rad / 2)
            return Qd(cos(rad / 2), a.x * s, a.y * s, a.z * s)
        }
        /** Same rotation axis, [k] times the angle (k in 0..1). */
        fun scaled(q: Qd, k: Double): Qd {
            val qq = if (q.w < 0) Qd(-q.w, -q.x, -q.y, -q.z) else q
            val ang = 2 * atan2(sqrt(qq.x * qq.x + qq.y * qq.y + qq.z * qq.z), qq.w)
            if (ang < 1e-9) return IDENTITY
            return axisAngle(V3d(qq.x, qq.y, qq.z), ang * k)
        }
    }
}

/** Joint names and rest-pose data a look rig needs, read off the avatar's GLB (tools/blender). */
internal class LookRig(
    /** Root-to-chest chain; the clips animate these. */
    val chest: List<String>,
    val neck: String,
    val head: String,
    /** Rest local rotations and translations of the neck and head (the clips do not key these two). */
    val neckRest: Qd, val neckOffset: V3d,
    val headRest: Qd, val headOffset: V3d,
    /** Head-local directions of the face's forward and up at rest. */
    val faceForward: V3d, val faceUp: V3d,
    /** Mid-point between the eyes, in head-local space. */
    val eyeOffset: V3d,
    /** Share of the turn the neck takes; the head takes the rest. */
    val neckShare: Double = 0.4,
)

/** Grandma's neck and head, from grandma.glb's rest pose: joint chain, rest local rotations (w,x,y,z)
 *  and offsets, the head's forward/up axes and the mid-eye point in head space. */
internal val GRANDMA_LOOK = LookRig(
    chest = listOf("Root", "pelvis", "spine_01", "spine_02", "spine_03"),
    neck = "neck_01", head = "head",
    neckRest = Qd(0.98980713, 0.14241453, 0.0, 0.0), neckOffset = V3d(0.0, 0.26424095, 0.00396806),
    headRest = Qd(0.98093414, -0.19434047, 0.0, 0.0), headOffset = V3d(0.0, 0.09682428, 0.0),
    faceForward = V3d(0.0, -0.04902, 0.9988), faceUp = V3d(0.0, 0.9988, 0.04902),
    eyeOffset = V3d(0.0, 0.0388, 0.0738),
)

/** Where the viewer is relative to her head at rest: yaw/pitch to turn by, her eye point and face direction. */
internal data class Aim(val yaw: Double, val pitch: Double, val eye: V3d, val face: V3d)

/** Neck and head rotations for a turn, as joint-local rotations and in model space. */
internal data class HeadPose(val neckLocal: Qd, val headLocal: Qd, val neckModel: Qd, val headModel: Qd)

internal object LookMath {
    /** A stage-space point in the model space of an avatar standing at [pos], turned [yawDeg] about up. */
    fun toModel(p: V3d, pos: V3d, yawDeg: Double): V3d =
        Qd.axisAngle(V3d.UP, Math.toRadians(yawDeg)).conj().rotate(p - pos)

    /** Yaw and pitch from the rest head's facing to [target], seen from between her eyes. */
    fun aim(rig: LookRig, chestQ: Qd, chestP: V3d, target: V3d): Aim {
        val base = chestQ * rig.neckRest * rig.headRest
        val headPos = chestP + chestQ.rotate(rig.neckOffset) + (chestQ * rig.neckRest).rotate(rig.headOffset)
        val eye = headPos + base.rotate(rig.eyeOffset)
        val face = base.rotate(rig.faceForward).normalized()
        val d = (target - eye).normalized()
        val yaw = signedYaw(face, d)
        val pitch = Math.toDegrees(asin(d.y.coerceIn(-1.0, 1.0)) - asin(face.y.coerceIn(-1.0, 1.0)))
        return Aim(yaw, pitch, eye, face)
    }

    /** Neck and head rotations that turn her rest head by [yaw]/[pitch]/[roll], the neck taking its share. */
    fun solve(rig: LookRig, chestQ: Qd, yaw: Double, pitch: Double, roll: Double): HeadPose {
        val base = chestQ * rig.neckRest * rig.headRest
        val face = base.rotate(rig.faceForward).normalized()
        val r = turn(face, yaw, pitch, roll)
        val rn = Qd.scaled(r, rig.neckShare)
        val neckModel = (rn * chestQ * rig.neckRest).normalized()
        val headModel = (r * base).normalized()
        return HeadPose(
            neckLocal = (chestQ.conj() * neckModel).normalized(),
            headLocal = (neckModel.conj() * headModel).normalized(),
            neckModel = neckModel, headModel = headModel,
        )
    }

    /** Model-space rotation: yaw about up, then pitch about the turned face's horizontal axis, then roll. */
    fun turn(face: V3d, yawDeg: Double, pitchDeg: Double, rollDeg: Double): Qd {
        val ry = Qd.axisAngle(V3d.UP, Math.toRadians(yawDeg))
        val f1 = ry.rotate(face)
        val axis = (f1 cross V3d.UP).let { if (it.length() < 1e-6) V3d(-1.0, 0.0, 0.0) else it.normalized() }
        val rp = Qd.axisAngle(axis, Math.toRadians(pitchDeg))
        val f2 = rp.rotate(f1)
        val rr = Qd.axisAngle(f2, Math.toRadians(rollDeg))
        return (rr * rp * ry).normalized()
    }

    /** Signed angle (deg) from [from] to [to] about the up axis, on the horizontal plane. */
    fun signedYaw(from: V3d, to: V3d): Double {
        val a = V3d(from.x, 0.0, from.z).normalized()
        val b = V3d(to.x, 0.0, to.z).normalized()
        return Math.toDegrees(atan2((a cross b).y, a dot b))
    }
}
