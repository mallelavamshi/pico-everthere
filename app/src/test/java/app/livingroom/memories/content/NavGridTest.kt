package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NavGridTest {
    /** A 0.5 m grid of x in [x0, x1], z in [z0, z1] (tile centres), minus [holes]. */
    private fun floor(x0: Int, x1: Int, z0: Int, z1: Int, holes: Set<Pair<Int, Int>> = emptySet()) =
        (x0..x1).flatMap { i -> (z0..z1).map { k -> i to k } }.filter { it !in holes }.map { (i, k) -> i * 0.5 to k * 0.5 }

    private fun assertClear(g: NavGrid, path: List<XZ>) {
        for (i in 0 until path.size - 1) assertTrue("segment $i ${path[i]} -> ${path[i + 1]} crosses blocked floor", g.clear(path[i], path[i + 1]))
    }

    @Test
    fun anOpenRoomIsCrossedInOneStraightLine() {
        val g = NavGrid(floor(0, 8, 0, 4))
        val p = g.path(XZ(0.0, 0.0), XZ(4.0, 2.0))!!
        assertEquals(listOf(XZ(0.0, 0.0), XZ(4.0, 2.0)), p)
    }

    @Test
    fun aWallInTheWayIsWalkedAround() {
        // a wall along x = 2 m from z = 0 to z = 1.5 m; the gap is at z = 2 m
        val wall = (0..3).map { 4 to it }.toSet()
        val g = NavGrid(floor(0, 8, 0, 4, wall))
        val p = g.path(XZ(0.0, 0.0), XZ(4.0, 0.0))!!
        assertTrue("goes round the wall: $p", p.size >= 3)
        assertTrue("passes the gap", p.any { it.z >= 1.9 })
        assertEquals(XZ(0.0, 0.0), p.first()); assertEquals(XZ(4.0, 0.0), p.last())
        assertClear(g, p)
    }

    @Test
    fun startingOffTheGridJoinsTheNearestTile() {
        // like getting up from the sofa: she starts 0.07 m off the tile centres
        val g = NavGrid(floor(-4, 2, -3, -3))
        val p = g.path(XZ(0.0, -1.43), XZ(-2.0, -1.5))!!
        assertEquals(XZ(0.0, -1.43), p.first()); assertEquals(XZ(-2.0, -1.5), p.last())
        assertClear(g, p)
    }

    @Test
    fun separateFloorsHaveNoPath() {
        val g = NavGrid(floor(0, 2, 0, 2) + floor(6, 8, 0, 2))
        assertNull(g.path(XZ(0.0, 0.0), XZ(4.0, 0.0)))
    }

    @Test
    fun aBlockedSpotIsAvoidedOrRefused() {
        // a corridor two tiles wide; someone standing in it blocks one lane
        val g = NavGrid(floor(0, 8, 0, 1))
        val p = g.path(XZ(0.0, 0.0), XZ(4.0, 0.0)) { x, z -> x in 1.9..2.1 && z < 0.1 }!!
        assertTrue("steps aside: $p", p.any { it.z > 0.4 })
        // blocking both lanes leaves no way through
        assertNull(g.path(XZ(0.0, 0.0), XZ(4.0, 0.0)) { x, _ -> x in 1.9..2.1 })
    }

    @Test
    fun nearestFreeTile() {
        val g = NavGrid(floor(0, 4, 0, 0))
        assertEquals(XZ(1.0, 0.0), g.nearest(XZ(1.1, 0.4)))
        assertEquals(XZ(1.5, 0.0), g.nearest(XZ(1.1, 0.4)) { x, _ -> x < 1.2 })
    }
}
