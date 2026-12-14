package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Test
import kotlin.math.cos
import kotlin.math.sin

class LocomotionTest {

    private fun close(want: V3d, got: V3d, tol: Double = 1e-9) {
        assertEquals("x", want.x, got.x, tol); assertEquals("y", want.y, got.y, tol); assertEquals("z", want.z, got.z, tol)
    }

    private fun facing(yawDeg: Double) = V3d(sin(Math.toRadians(yawDeg)), 0.0, cos(Math.toRadians(yawDeg)))

    // the chair in vh_room: at the viewer spot, facing the sofa (-Z)
    private val chair = ChairSpot(V3d(0.0, 0.38, 0.015), 180.0, V3d(0.0, 0.37, -0.03), V3d(0.86, 0.73, 0.73))

    @Test
    fun yawTurnsPlusZTheAvatarWay() {
        close(V3d(1.0, 0.0, 0.0), WorldPose(90.0).toStage(V3d(0.0, 0.0, 1.0)))
        close(V3d(0.0, 0.0, -1.0), WorldPose(180.0).toStage(V3d(0.0, 0.0, 1.0)))
        assertEquals(90.0, Locomotion.headYaw(V3d(1.0, 0.0, 0.0)), 1e-9)
        assertEquals(180.0, Locomotion.headYaw(V3d(0.0, 0.0, -1.0)), 1e-9)
    }

    @Test
    fun toWorldUndoesToStage() {
        val pose = WorldPose(37.0, V3d(0.4, -0.3, 2.1))
        val p = V3d(-1.2, 1.6, 0.7)
        close(p, pose.toWorld(pose.toStage(p)))
        close(p, pose.toStage(pose.toWorld(p)))
    }

    @Test
    fun standingPutsTheSpotUnderTheHeadAndKeepsTheFloor() {
        val pose = WorldPose(-63.0, V3d(0.2, 0.5, -0.4))
        val head = V3d(0.31, 1.65, -0.12)
        val after = Locomotion.standAt(pose, head, -2.5, 1.0)
        val spot = after.toStage(V3d(-2.5, 0.0, 1.0))
        close(V3d(head.x, 0.0, head.z), spot)
        assertEquals(-63.0, after.yawDeg, 1e-9)
        assertEquals(0.0, after.offset.y, 1e-9)
    }

    @Test
    fun sittingFacesTheChairWhereTheHeadLooksAtSeatedEyeHeight() {
        for (headYaw in listOf(180.0, 0.0, 90.0, -135.0, 61.0)) {
            val head = V3d(0.4, 1.65, -0.2)
            val pose = Locomotion.sitIn(chair, head, headYaw)
            // seat right under the head
            val seat = pose.toStage(V3d(chair.seat.x, 0.0, chair.seat.z))
            assertEquals(head.x, seat.x, 1e-9); assertEquals(head.z, seat.z, 1e-9)
            // the eyes are at seated height in the room
            assertEquals(chair.seat.y + Locomotion.EYE_ABOVE_SEAT, pose.toWorld(head).y, 1e-9)
            // the chair faces the way the head faces
            val ahead = pose.toStage(chair.seat + facing(chair.facingDeg)) - pose.toStage(chair.seat)
            close(facing(headYaw), V3d(ahead.x, 0.0, ahead.z), 1e-9)
        }
    }

    @Test
    fun startingSeatedFacingForwardLeavesTheRoomUnturned() {
        // the headset starts at the origin looking down -Z, which is the way the chair faces
        val pose = Locomotion.sitIn(chair, V3d(0.0, 1.65, 0.0), Locomotion.headYaw(V3d(0.0, 0.0, -1.0)))
        assertEquals(0.0, pose.yawDeg, 1e-9)
        close(V3d(0.0, 1.65 - 0.38 - Locomotion.EYE_ABOVE_SEAT, -0.015), pose.offset, 1e-9)
    }

    @Test
    fun steppingMovesTheWayTheHeadFacesInTheRoom() {
        val tiles = (-4..4).flatMap { i -> (-4..4).map { k -> i * 0.5 to k * 0.5 } }
        val pose = WorldPose(40.0, V3d(0.3, 0.0, -0.2))
        val head = V3d(0.1, 1.65, 0.05)
        val yaw = 200.0
        val before = pose.toWorld(head)
        val after = Locomotion.step(pose, head, yaw, 0.5, 0.0, tiles)!!
        val now = after.toWorld(head)
        // moved half a metre, along the head's facing as seen in the room
        val want = Locomotion.dirToWorld(pose, Locomotion.facing(yaw)) * 0.5
        assertEquals(want.x, now.x - before.x, 1e-9); assertEquals(want.z, now.z - before.z, 1e-9)
        assertEquals(0.0, after.offset.y, 1e-9)
        // a sidestep to the right is a quarter turn clockwise from ahead: facing -Z, right is +X
        val side = Locomotion.step(WorldPose(), V3d(0.0, 1.65, 0.0), 180.0, 0.0, 0.5, tiles)!!
        close(V3d(0.5, 1.65, 0.0), side.toWorld(V3d(0.0, 1.65, 0.0)), 1e-9)
    }

    @Test
    fun steppingOffTheFloorIsRefused() {
        val tiles = listOf(0.0 to 0.0, 0.0 to -0.5)
        assertEquals(null, Locomotion.step(WorldPose(), V3d(0.0, 1.65, 0.0), 180.0, 0.0, 1.0, tiles))
        assertEquals(true, Locomotion.step(WorldPose(), V3d(0.0, 1.65, 0.0), 180.0, 0.5, 0.0, tiles) != null)
    }

    @Test
    fun standingUpGoesToTheNearestTileOnTheFloor() {
        val tiles = listOf(-1.0 to -0.5, 3.0 to 3.0)
        val seated = Locomotion.sitIn(chair, V3d(0.0, 1.65, 0.0), 180.0)
        val up = Locomotion.standUp(seated, V3d(0.0, 1.65, 0.0), tiles)!!
        close(V3d(-1.0, 1.65, -0.5), up.toWorld(V3d(0.0, 1.65, 0.0)), 1e-9)
        assertEquals(0.0, up.offset.y, 1e-9)
    }

    @Test
    fun nearestTile() {
        val tiles = listOf(0.0 to 0.5, -1.0 to -1.0, 2.0 to 0.0)
        assertEquals(-1.0 to -1.0, Locomotion.nearestTile(tiles, -0.8, -0.7))
        assertEquals(null, Locomotion.nearestTile(emptyList(), 0.0, 0.0))
    }
}
