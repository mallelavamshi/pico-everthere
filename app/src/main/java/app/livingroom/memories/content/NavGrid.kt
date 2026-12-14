package app.livingroom.memories.content

import java.util.PriorityQueue
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

/** A point on the floor, in the room's frame (metres). */
data class XZ(val x: Double, val z: Double) {
    fun dist(o: XZ) = hypot(x - o.x, z - o.z)
}

/**
 * The walkable floor as a grid of tile centres [tile] metres apart (from the room build's walk tiles),
 * and the shortest walk between two floor points that keeps her body on open floor.
 * [blocked] arguments mark floor to keep off, such as where the user is standing.
 */
class NavGrid(tiles: List<Pair<Double, Double>>, private val tile: Double = 0.5) {
    private val cells: Set<Long> = tiles.mapTo(HashSet()) { key(cell(it.first), cell(it.second)) }

    private fun cell(v: Double) = (v / tile).roundToInt()
    private fun key(i: Int, k: Int) = (i.toLong() shl 32) or (k.toLong() and 0xffffffffL)
    private fun free(i: Int, k: Int, blocked: Blocked?) =
        key(i, k) in cells && (blocked == null || !blocked(i * tile, k * tile))

    /** The nearest open tile centre to [p], or null when there is none. */
    fun nearest(p: XZ, blocked: Blocked? = null): XZ? {
        val i0 = cell(p.x); val k0 = cell(p.z)
        var best: XZ? = null
        var bestD = Double.MAX_VALUE
        for (r in 0..SEARCH_RINGS) {
            for (i in i0 - r..i0 + r) for (k in k0 - r..k0 + r) {
                if (max(abs(i - i0), abs(k - k0)) != r || !free(i, k, blocked)) continue
                val c = XZ(i * tile, k * tile)
                val d = c.dist(p)
                if (d < bestD) { bestD = d; best = c }
            }
            // a tile found in ring r can only be beaten from ring r + 1
            if (best != null && bestD < r * tile) break
        }
        return best
    }

    /**
     * Shortest walk from [from] to [to], as corner points (both ends included), or null when no open floor
     * joins them. Off-grid ends (the sofa, a spot in front of a cupboard) join their nearest open tile.
     */
    fun path(from: XZ, to: XZ, blocked: Blocked? = null): List<XZ>? {
        val a = nearest(from, blocked) ?: return null
        val b = nearest(to, blocked) ?: return null
        val cellsPath = aStar(cell(a.x), cell(a.z), cell(b.x), cell(b.z), blocked) ?: return null
        val raw = ArrayList<XZ>(cellsPath.size + 2)
        raw += from
        cellsPath.forEach { (i, k) -> raw += XZ(i * tile, k * tile) }
        raw += to
        return smooth(raw.distinct(), blocked)
    }

    /** Whether walking straight from [a] to [b] keeps her body (about [BODY] m either side) on open floor. */
    fun clear(a: XZ, b: XZ, blocked: Blocked? = null): Boolean {
        val n = max(1, ceil(a.dist(b) / SAMPLE).toInt())
        for (s in 0..n) {
            val f = s.toDouble() / n
            val x = a.x + (b.x - a.x) * f
            val z = a.z + (b.z - a.z) * f
            for ((dx, dz) in BODY_OFFSETS) if (!free(cell(x + dx), cell(z + dz), blocked)) return false
        }
        return true
    }

    private fun aStar(si: Int, sk: Int, gi: Int, gk: Int, blocked: Blocked?): List<Pair<Int, Int>>? {
        val start = key(si, sk); val goal = key(gi, gk)
        val g = HashMap<Long, Double>().apply { put(start, 0.0) }
        val came = HashMap<Long, Long>()
        val open = PriorityQueue<Pair<Long, Double>>(compareBy { it.second })
        open += start to h(si, sk, gi, gk)
        while (open.isNotEmpty()) {
            val (cur, _) = open.poll()
            if (cur == goal) {
                val out = ArrayList<Pair<Int, Int>>()
                var c: Long? = cur
                while (c != null) { out += (c shr 32).toInt() to c.toInt(); c = came[c] }
                return out.reversed()
            }
            val ci = (cur shr 32).toInt(); val ck = cur.toInt()
            for ((di, dk) in NEIGHBOURS) {
                val ni = ci + di; val nk = ck + dk
                if (!free(ni, nk, blocked)) continue
                // no cutting corners past furniture
                if (di != 0 && dk != 0 && (!free(ci + di, ck, blocked) || !free(ci, ck + dk, blocked))) continue
                val nkey = key(ni, nk)
                val cost = g.getValue(cur) + if (di != 0 && dk != 0) SQRT2 else 1.0
                if (cost < (g[nkey] ?: Double.MAX_VALUE)) {
                    g[nkey] = cost; came[nkey] = cur
                    open += nkey to cost + h(ni, nk, gi, gk)
                }
            }
        }
        return null
    }

    /** Octile distance in tiles. */
    private fun h(i: Int, k: Int, gi: Int, gk: Int): Double {
        val dx = abs(i - gi).toDouble(); val dz = abs(k - gk).toDouble()
        return max(dx, dz) + (SQRT2 - 1) * min(dx, dz)
    }

    /** Drops corners she can walk straight past (from each point, the farthest point in a clear line). */
    private fun smooth(p: List<XZ>, blocked: Blocked?): List<XZ> {
        if (p.size <= 2) return p
        val out = arrayListOf(p[0])
        var i = 0
        while (i < p.size - 1) {
            var j = p.size - 1
            while (j > i + 1 && !clear(p[i], p[j], blocked)) j--
            out += p[j]
            i = j
        }
        return out
    }

    companion object {
        private const val SEARCH_RINGS = 12
        private const val SAMPLE = 0.1
        /** Half her body width when checking a straight line (m). */
        private const val BODY = 0.15
        private val BODY_OFFSETS = listOf(0.0 to 0.0, BODY to 0.0, -BODY to 0.0, 0.0 to BODY, 0.0 to -BODY)
        private val SQRT2 = sqrt(2.0)
        private val NEIGHBOURS = listOf(1 to 0, -1 to 0, 0 to 1, 0 to -1, 1 to 1, 1 to -1, -1 to 1, -1 to -1)
    }
}

/** True for floor to keep off at room point (x, z). */
typealias Blocked = (Double, Double) -> Boolean
