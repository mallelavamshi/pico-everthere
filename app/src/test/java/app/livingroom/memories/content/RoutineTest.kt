package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.hypot
import kotlin.random.Random

class RoutineTest {
    /** Always rolls 0: every "maybe" happens, and picks take the first option. */
    private val yes = object : Random() { override fun nextBits(bitCount: Int) = 0 }
    /** Always rolls just under 1: every "maybe" is declined. */
    private val no = object : Random() {
        override fun nextBits(bitCount: Int) = if (bitCount >= 32) -1 else (1 shl bitCount) - 1
    }

    private val window = Spot("window", XZ(-2.0, -2.5), V3d(-1.2, 1.5, -5.1))
    private val dining = Spot("dining", XZ(-3.0, -2.5), V3d(-2.4, 0.78, -3.6))
    private val sofa = XZ(0.0, -1.43)
    private val floor = (-12..1).flatMap { i -> (-8..1).map { k -> XZ(i * 0.5, k * 0.5) } }

    private fun routine(rng: Random) = Routine(listOf(window, dining), sofa, floor, rng)

    private fun situation(
        pose: Pose = Pose.SEATED, at: XZ = sofa, since: Double = 0.0, spot: String? = null, visits: Int = 0,
        userSeated: Boolean = true, user: XZ = XZ(0.0, 0.0), userStill: Double = 0.0,
        lastCameAt: Double = -1000.0, linesLeft: List<String> = emptyList(), t: Double = 100.0,
    ) = Situation(t, pose, at, since, spot, visits, userSeated, user, userStill, lastCameAt, linesLeft)

    @Test
    fun seatedTogetherSheTellsHerNextMemory() {
        val plan = routine(no).next(situation(linesLeft = listOf("line2", "line3")))
        assertEquals(Act.Say("line2"), plan.first())
    }

    @Test
    fun aftertalkingSheRestsBeforeGettingUp() {
        val plan = routine(yes).next(situation(since = 5.0))
        assertEquals(1, plan.size)
        assertTrue(plan[0] is Act.Linger && (plan[0] as Act.Linger).look == Look.User)
    }

    @Test
    fun afterAWhileSheGetsUpAndGoesSomewhere() {
        val plan = routine(yes).next(situation(since = Routine.MIN_SIT + 1))
        assertEquals(Act.StandUp, plan[0])
        val walk = plan[1] as Act.WalkTo
        assertEquals(window.stand, walk.to); assertEquals("window", walk.spot)
        assertEquals(window.yaw, (plan[2] as Act.Turn).yawDeg, 1e-9)
        assertEquals(Look.At(window.look), (plan[3] as Act.Linger).look)
    }

    @Test
    fun sheDoesNotGetUpEveryTimeSheCould() {
        val plan = routine(no).next(situation(since = Routine.MIN_SIT + 1))
        assertTrue(plan.single() is Act.Linger)
    }

    @Test
    fun sheGoesSomewhereNewOrHome() {
        // at the window, the user still in the armchair, the dice say stay out: she picks the other spot
        val plan = routine(no).next(situation(Pose.STANDING, window.stand, spot = "window", visits = 1))
        assertEquals("dining", (plan[0] as Act.WalkTo).spot)
        // after two places she always comes back to sit
        val home = routine(no).next(situation(Pose.STANDING, dining.stand, spot = "dining", visits = 2))
        assertEquals(listOf(Act.WalkTo(sofa), Act.Turn(Routine.SOFA_YAW), Act.SitDown), home)
    }

    @Test
    fun sheTurnsToTheUserWhoComesClose() {
        val plan = routine(no).next(situation(Pose.STANDING, window.stand, spot = "window", visits = 1,
            userSeated = false, user = XZ(-1.5, -1.5)))
        assertEquals(Act.FaceUser, plan[0])
        assertEquals(Look.User, (plan[1] as Act.Linger).look)
    }

    @Test
    fun sheComesOverToAUserWhoIsStandingAround() {
        val user = XZ(-5.0, 0.0)
        val plan = routine(no).next(situation(Pose.STANDING, window.stand, spot = "window", visits = 1,
            userSeated = false, user = user, userStill = Routine.COME_AFTER + 1))
        val walk = plan[0] as Act.WalkTo
        val d = hypot(walk.to.x - user.x, walk.to.z - user.z)
        assertTrue("stops at a polite distance: $d", d in Routine.COME_MIN..Routine.COME_MAX)
        assertEquals(Routine.COME, walk.spot)
        assertEquals(Act.FaceUser, plan[1])
        // not again straight away
        val again = routine(no).next(situation(Pose.STANDING, walk.to, spot = Routine.COME, visits = 1,
            userSeated = false, user = XZ(-5.0, -4.0), userStill = Routine.COME_AFTER + 1, lastCameAt = 95.0))
        assertTrue((again[0] as? Act.WalkTo)?.spot != Routine.COME)
    }

    @Test
    fun sheNeverHeadsForTheSpotTheUserIsStandingOn() {
        repeat(20) { seed ->
            val plan = routine(Random(seed)).next(situation(since = Routine.MIN_SIT + 1, userSeated = false,
                user = window.stand))
            plan.filterIsInstance<Act.WalkTo>().forEach { assertTrue("seed $seed: $it", it.spot != "window") }
        }
    }
}
