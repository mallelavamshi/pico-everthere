package app.livingroom.memories.content

import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

// In-app walking. The headset may only move about a metre before PICO's safety circle fades the app
// out (the emulator shows its simulated real room there), so the user gets about by moving the *room*
// instead: one "world" entity holds the room, the avatar and the tap targets, and its pose is set so
// the chosen spot ends up under the user's head. Kept free of SDK types so unit tests run on the JVM.
//
// Stage space: the headset's frame (metres, +Y up, origin on the floor where the app started).
// World space: the room's own frame (the room GLB's coordinates).
// Yaw is degrees about +Y, the same way as the avatar's: yaw ψ turns +Z toward (sin ψ, 0, cos ψ).

/** Where the room is put in stage space: turned by [yawDeg] about +Y, then moved by [offset]. */
internal data class WorldPose(val yawDeg: Double = 0.0, val offset: V3d = V3d(0.0, 0.0, 0.0)) {

    private val c get() = cos(Math.toRadians(yawDeg))
    private val s get() = sin(Math.toRadians(yawDeg))

    /** A room point as the headset sees it. */
    fun toStage(p: V3d) = V3d(p.x * c + p.z * s, p.y, -p.x * s + p.z * c) + offset

    /** A headset-space point in the room's frame. */
    fun toWorld(p: V3d): V3d {
        val d = p - offset
        return V3d(d.x * c - d.z * s, d.y, d.x * s + d.z * c)
    }
}

/** A chair the user can sit in: seat point (floor under it is y = 0), the way a seated person faces, and its tap box. */
internal data class ChairSpot(val seat: V3d, val facingDeg: Double, val boxCenter: V3d, val boxSize: V3d)

internal object Locomotion {

    /** Seat-to-eye height for a seated adult (m). */
    const val EYE_ABOVE_SEAT = 0.76

    /** Which way the head faces (yaw about +Y), from its forward vector in stage space. */
    fun headYaw(forward: V3d): Double = Math.toDegrees(atan2(forward.x, forward.z))

    /** Stand on room point [spot] (floor level): it goes under [head]; the room keeps its turn and stays on the floor. */
    fun standAt(pose: WorldPose, head: V3d, spotX: Double, spotZ: Double): WorldPose {
        val turned = WorldPose(pose.yawDeg).toStage(V3d(spotX, 0.0, spotZ))
        return WorldPose(pose.yawDeg, V3d(head.x - turned.x, 0.0, head.z - turned.z))
    }

    /**
     * Sit in [chair]: the room turns so the chair faces where the head faces now, its seat goes under the
     * head, and the room rises or sinks so the eyes are at seated height above the seat, however tall the
     * user is standing (or sitting) for real.
     */
    fun sitIn(chair: ChairSpot, head: V3d, headYawDeg: Double, eyeAboveSeat: Double = EYE_ABOVE_SEAT): WorldPose {
        val yaw = wrap(headYawDeg - chair.facingDeg)
        val seat = WorldPose(yaw).toStage(V3d(chair.seat.x, 0.0, chair.seat.z))
        val eye = chair.seat.y + eyeAboveSeat
        return WorldPose(yaw, V3d(head.x - seat.x, head.y - eye, head.z - seat.z))
    }

    /** The way yaw [deg] points, as a horizontal unit vector. */
    fun facing(deg: Double) = V3d(sin(Math.toRadians(deg)), 0.0, cos(Math.toRadians(deg)))

    /** A stage-space direction in the room's frame (turn only, no offset). */
    fun dirToWorld(pose: WorldPose, v: V3d): V3d {
        val c = cos(Math.toRadians(pose.yawDeg)); val s = sin(Math.toRadians(pose.yawDeg))
        return V3d(v.x * c - v.z * s, v.y, v.x * s + v.z * c)
    }

    /**
     * Walk [ahead] metres the way the head faces and [right] metres to its right, standing. Returns the new
     * pose, or null when the spot is off the walkable floor (more than [reach] from every tile centre).
     */
    fun step(pose: WorldPose, head: V3d, headYawDeg: Double, ahead: Double, right: Double,
             tiles: List<Pair<Double, Double>>, reach: Double = TILE_REACH): WorldPose? {
        val here = pose.toWorld(head)
        val move = dirToWorld(pose, facing(headYawDeg) * ahead + facing(headYawDeg - 90.0) * right)
        val x = here.x + move.x; val z = here.z + move.z
        val near = nearestTile(tiles, x, z) ?: return null
        if ((near.first - x) * (near.first - x) + (near.second - z) * (near.second - z) > reach * reach) return null
        return standAt(pose, head, x, z)
    }

    /** Get up from a chair: stand on the walk tile nearest the user's spot in the room. */
    fun standUp(pose: WorldPose, head: V3d, tiles: List<Pair<Double, Double>>): WorldPose? {
        val here = pose.toWorld(head)
        val t = nearestTile(tiles, here.x, here.z) ?: return null
        return standAt(pose, head, t.first, t.second)
    }

    /** How far from a walk tile's centre still counts as walkable floor (a 0.5 m tile's corner is 0.35 m out). */
    const val TILE_REACH = 0.36

    /** The walk tile nearest to room point (x, z), or null when there are none. */
    fun nearestTile(tiles: List<Pair<Double, Double>>, x: Double, z: Double): Pair<Double, Double>? =
        tiles.minByOrNull { (tx, tz) -> (tx - x) * (tx - x) + (tz - z) * (tz - z) }

    fun wrap(deg: Double): Double {
        var d = deg % 360.0
        if (d > 180.0) d -= 360.0
        if (d <= -180.0) d += 360.0
        return d
    }
}
