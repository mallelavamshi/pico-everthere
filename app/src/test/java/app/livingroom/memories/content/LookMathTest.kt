package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.math.acos

/**
 * Checks the look-at maths against grandma.glb's rest pose: after the neck and head are turned by the
 * solved rotations, her face must point at the target. Rest values are the GLB's (tools/blender).
 */
class LookMathTest {
    private val rig = GRANDMA_LOOK

    /** Rest local rotation (w,x,y,z) and translation of Root, pelvis, spine_01..03, chained to the chest. */
    private val restChain = listOf(
        Qd(0.70665354, -0.7075597, 0.0, 0.0) to V3d(0.0, 0.00121339, 0.0),
        Qd(0.87491554, 0.48427552, 0.0, 0.0) to V3d(0.0, -0.03041319, 0.83008701),
        Qd(0.90928513, 0.41617373, 0.0, 0.0) to V3d(0.0, 0.08536428, 0.0),
        Qd(0.99609971, -0.0882346, 0.0, 0.0) to V3d(0.0, 0.06506045, 0.0),
        Qd(0.99948114, -0.03220939, 0.0, 0.0) to V3d(0.0, 0.09285194, 0.0),
    )

    private fun chest(): Pair<Qd, V3d> {
        var q = Qd.IDENTITY
        var p = V3d(0.0, 0.0, 0.0)
        for ((r, t) in restChain) {
            p += q.rotate(t)
            q = (q * r).normalized()
        }
        return q to p
    }

    private fun deg(a: V3d, b: V3d) = Math.toDegrees(acos((a.normalized() dot b.normalized()).coerceIn(-1.0, 1.0)))
    private fun near(a: V3d, b: V3d, tol: Double) =
        assertTrue("$a vs $b", abs(a.x - b.x) < tol && abs(a.y - b.y) < tol && abs(a.z - b.z) < tol)

    @Test fun restChestAndEyesMatchTheModel() {
        val (q, p) = chest()
        near(p, V3d(0.0, 1.058, 0.0142), 0.002)
        val aim = LookMath.aim(rig, q, p, V3d(0.0, 1.455, 3.0))
        near(aim.eye, V3d(0.0, 1.4552, 0.1374), 0.005)
        assertTrue("face ${aim.face}", deg(aim.face, V3d(0.0, 0.0, 1.0)) < 1.0)
    }

    @Test fun headEndsUpFacingTheTarget() {
        val (q, p) = chest()
        val targets = listOf(
            V3d(0.0, 1.70, 1.8),    // standing viewer ahead of her
            V3d(1.3, 1.30, 1.5),    // to her left
            V3d(-1.2, 0.90, 1.6),   // to her right and lower
            V3d(0.4, 2.00, 2.5),    // high and a little left
        )
        for (t in targets) {
            val aim = LookMath.aim(rig, q, p, t)
            val pose = LookMath.solve(rig, q, aim.yaw, aim.pitch, 0.0)
            // local rotations compose back to the model-space ones
            val head = (q * pose.neckLocal * pose.headLocal).normalized()
            assertTrue(deg(head.rotate(V3d(0.0, 0.0, 1.0)), pose.headModel.rotate(V3d(0.0, 0.0, 1.0))) < 0.01)
            assertTrue(deg(head.rotate(V3d(0.0, 1.0, 0.0)), pose.headModel.rotate(V3d(0.0, 1.0, 0.0))) < 0.01)
            // the turned face points at the target, seen from the rest eye point
            val face = head.rotate(rig.faceForward)
            val err = deg(face, t - aim.eye)
            assertTrue("target $t yaw=${aim.yaw} pitch=${aim.pitch} err=$err", err < 0.5)
            // and the head is not rolled: its side axis stays level
            val side = head.rotate(rig.faceUp) cross face
            assertTrue("roll for $t: side=$side", abs(side.normalized().y) < 0.03)
        }
    }

    @Test fun signsMatchHerLeftAndUp() {
        val (q, p) = chest()
        assertTrue(LookMath.aim(rig, q, p, V3d(1.5, 1.45, 1.5)).yaw > 30)     // +X is her left
        assertTrue(LookMath.aim(rig, q, p, V3d(-1.5, 1.45, 1.5)).yaw < -30)
        assertTrue(LookMath.aim(rig, q, p, V3d(0.0, 2.3, 1.5)).pitch > 20)
        assertTrue(LookMath.aim(rig, q, p, V3d(0.0, 0.5, 1.5)).pitch < -20)
    }

    @Test fun stageToModel() {
        // walking along +X (yaw 90) past a viewer at the origin who is ahead and to her right
        val m = LookMath.toModel(V3d(0.0, 1.6, 0.0), V3d(-1.0, 0.0, -1.4), 90.0)
        assertEquals(1.6, m.y, 1e-9)
        assertTrue("ahead: $m", m.z > 0.9)
        assertTrue("her right: $m", m.x < -1.3)
        // seated on the sectional facing +Z (yaw 0), viewer straight ahead
        val s = LookMath.toModel(V3d(0.0, 1.6, 0.0), V3d(0.0, 0.0, -1.805), 0.0)
        near(s, V3d(0.0, 1.6, 1.805), 1e-9)
    }

    @Test fun neckTakesItsShare() {
        val (q, _) = chest()
        val pose = LookMath.solve(rig, q, 50.0, 0.0, 0.0)
        val restNeck = (q * rig.neckRest).rotate(V3d(0.0, 0.0, 1.0))
        val neck = pose.neckModel.rotate(V3d(0.0, 0.0, 1.0))
        val share = LookMath.signedYaw(restNeck, neck)
        assertEquals(50.0 * rig.neckShare, share, 1.0)
    }
}
