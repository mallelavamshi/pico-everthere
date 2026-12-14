package app.livingroom.memories.content

import kotlin.math.atan2
import kotlin.random.Random

/** A place grandma likes to go: where she stands, and what she looks at there. */
internal data class Spot(val name: String, val stand: XZ, val look: V3d) {
    /** The way she faces there (degrees about +Y, +Z = 0). */
    val yaw: Double get() = Math.toDegrees(atan2(look.x - stand.x, look.z - stand.z))
}

/** What she looks at while lingering. */
internal sealed class Look {
    object User : Look() { override fun toString() = "User" }
    data class At(val p: V3d) : Look()
}

/**
 * One thing her body does. Plans are lists of these; the director plays them in order. They are also the
 * actions a conversation model will be given later, so they stay few and plain.
 */
internal sealed class Act {
    object StandUp : Act() { override fun toString() = "StandUp" }
    object SitDown : Act() { override fun toString() = "SitDown" }
    /** Walk over open floor to [to]; [spot] names where she arrives (a [Spot], [Routine.COME], or none). */
    data class WalkTo(val to: XZ, val spot: String? = null) : Act()
    data class Turn(val yawDeg: Double) : Act()
    object FaceUser : Act() { override fun toString() = "FaceUser" }
    /** Stay put for [seconds]; something the user does may cut it short. */
    data class Linger(val seconds: Double, val look: Look) : Act()
    data class Say(val line: String) : Act()
}

internal enum class Pose { SEATED, STANDING }

/** What she knows when choosing what to do next (room frame, seconds). */
internal data class Situation(
    val t: Double,
    val pose: Pose,
    val at: XZ,
    /** How long she has been sitting, or standing where she is. */
    val since: Double,
    /** The spot she is at, if any. */
    val spot: String?,
    /** Places visited since she last sat down. */
    val visits: Int,
    val userSeated: Boolean,
    val user: XZ,
    /** How long the user has stayed in about the same place. */
    val userStill: Double,
    val lastCameAt: Double,
    /** Memories still to tell in this sitting, in order. */
    val linesLeft: List<String>,
)

/**
 * Her own routine when nobody is telling her what to do: sit and share memories with the user, rest,
 * get up now and then to look out of the window or potter in the kitchen, come over to a user who is
 * standing about, turn to someone who comes close, and come back to the sofa. Pure logic: [rng] makes
 * the choices, so tests can fix them.
 */
internal class Routine(
    private val spots: List<Spot>,
    /** Where she stands to sit down on the sofa. */
    private val sofa: XZ,
    /** Open floor (tile centres), for choosing where to stand near the user. */
    private val floor: List<XZ>,
    private val rng: Random = Random.Default,
) {
    fun next(s: Situation): List<Act> = when (s.pose) {
        Pose.SEATED -> seated(s)
        Pose.STANDING -> standing(s)
    }

    private fun seated(s: Situation): List<Act> {
        if (s.userSeated && s.linesLeft.isNotEmpty()) return listOf(Act.Say(s.linesLeft.first()), Act.Linger(LINE_PAUSE, Look.User))
        if (wantsToCome(s)) comeTo(s)?.let { return listOf(Act.StandUp) + it }
        if (s.since >= MIN_SIT && roll() < GET_UP_CHANCE) visit(s)?.let { return listOf(Act.StandUp) + it }
        return listOf(Act.Linger(between(REST), Look.User))
    }

    private fun standing(s: Situation): List<Act> {
        if (!s.userSeated && s.at.dist(s.user) < NEAR) return listOf(Act.FaceUser, Act.Linger(between(CHAT), Look.User))
        if (wantsToCome(s)) comeTo(s)?.let { return it }
        val goHome = s.visits >= MAX_VISITS || roll() < if (s.userSeated) HOME_CHANCE_USER_SEATED else HOME_CHANCE
        if (!goHome) visit(s)?.let { return it }
        return home()
    }

    /** Back to the sofa and sit down. */
    fun home(): List<Act> = listOf(Act.WalkTo(sofa), Act.Turn(SOFA_YAW), Act.SitDown)

    private fun visit(s: Situation): List<Act>? {
        val options = spots.filter { it.name != s.spot && (s.userSeated || it.stand.dist(s.user) > CLEARANCE) }
        if (options.isEmpty()) return null
        return visitPlan(options[pick(options.size)])
    }

    /** Walk to [sp], turn to what it looks at, and look at it a while (also used when she is asked to). */
    fun visitPlan(sp: Spot, dwell: Double = between(DWELL)): List<Act> =
        listOf(Act.WalkTo(sp.stand, sp.name), Act.Turn(sp.yaw), Act.Linger(dwell, Look.At(sp.look)))

    private fun wantsToCome(s: Situation) = !s.userSeated && s.userStill >= COME_AFTER &&
        s.at.dist(s.user) > COME_FROM && s.t - s.lastCameAt > COME_EVERY

    /** Walk over to stand at a polite distance from the user and face them, or null if there's no room. */
    fun comeTo(s: Situation): List<Act>? {
        val best = floor.filter { it.dist(s.user) in COME_MIN..COME_MAX }.minByOrNull { it.dist(s.at) } ?: return null
        return listOf(Act.WalkTo(best, COME), Act.FaceUser, Act.Linger(between(CHAT), Look.User))
    }

    private fun roll() = rng.nextDouble()
    private fun pick(n: Int) = (rng.nextDouble() * n).toInt().coerceIn(0, n - 1)
    private fun between(r: ClosedFloatingPointRange<Double>) = r.start + (r.endInclusive - r.start) * rng.nextDouble()

    companion object {
        /** The way she faces seated on the sofa: toward the armchair. */
        const val SOFA_YAW = 0.0
        /** The spot name for "next to the user". */
        const val COME = "user"
        /** Seconds she stays seated before she may get up. */
        const val MIN_SIT = 25.0
        const val GET_UP_CHANCE = 0.55
        const val HOME_CHANCE = 0.4
        const val HOME_CHANCE_USER_SEATED = 0.65
        const val MAX_VISITS = 2
        const val LINE_PAUSE = 2.2
        val REST = 8.0..15.0
        val DWELL = 7.0..12.0
        val CHAT = 6.0..9.0
        /** Closer than this (m) and she turns to the user. */
        const val NEAR = 1.6
        /** She keeps spots this far (m) from a standing user. */
        const val CLEARANCE = 0.9
        /** She comes over to a user who has stood still this long (s), at least this far away (m), at most this often. */
        const val COME_AFTER = 6.0
        const val COME_FROM = 2.2
        const val COME_EVERY = 45.0
        /** And stops this far (m) from them. */
        const val COME_MIN = 0.9
        const val COME_MAX = 1.4
    }
}
