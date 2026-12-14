package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class LiveSpeechTest {
    private val ms = 1_000_000L
    private fun idx(name: String) = FaceShapes.index(name)

    /** "hello" spoken over 500 ms: one character per 100 ms. */
    private val hello = listOf("h", "e", "l", "l", "o")
    private val starts = listOf(0, 100, 200, 300, 400)
    private val durs = listOf(100, 100, 100, 100, 100)

    /** Feeds loud frames every 10 ms over [fromMs, toMs). */
    private fun speak(s: LiveSpeech, fromMs: Long, toMs: Long, rms: Float = 6000f) {
        var t = fromMs
        while (t < toMs) { s.onFrame(t * ms, rms); t += 10 }
    }

    @Test fun lettersMapToMouthShapes() {
        assertEquals(idx("vrc.v_th"), LiveSpeech.viseme(listOf("t", "h", "e"), 0))
        assertEquals(idx("vrc.v_th"), LiveSpeech.viseme(listOf("t", "h", "e"), 1))
        assertEquals(idx("vrc.v_ee"), LiveSpeech.viseme(listOf("t", "h", "e"), 2))
        assertEquals(idx("vrc.v_pp"), LiveSpeech.viseme(listOf("M"), 0))
        assertEquals(idx("vrc.v_ch"), LiveSpeech.viseme(listOf("s", "h"), 0))
        assertEquals(-1, LiveSpeech.viseme(listOf(" "), 0))
        assertEquals(-1, LiveSpeech.viseme(listOf(","), 0))
    }

    @Test fun timingsStartWhenHerSoundStarts() {
        val s = LiveSpeech(latencyMs = 0.0)
        s.onAlignment(0, 7, hello, starts, durs)   // timings arrive first, ahead of the sound
        s.onFrame(500 * ms, 10f)                    // quiet
        speak(s, 1000, 1600)                        // her sound starts at 1000 ms
        assertEquals(idx("vrc.v_ee"), s.visemeAt(1150 * ms))   // 150 ms in: "e"
        assertEquals(idx("vrc.v_oh"), s.visemeAt(1450 * ms))   // 450 ms in: "o"
    }

    @Test fun lateTimingsJoinTheSoundAlreadyPlaying() {
        val s = LiveSpeech(latencyMs = 0.0)
        speak(s, 1000, 1300)
        s.onAlignment(1100 * ms, 3, hello, starts, durs)
        assertEquals(idx("vrc.v_nn"), s.visemeAt(1250 * ms))
    }

    @Test fun chunksOfOneResponsePlayBackToBack() {
        val s = LiveSpeech(latencyMs = 0.0)
        s.onAlignment(0, 1, hello, starts, durs)
        s.onAlignment(0, 1, listOf("m", "a"), listOf(0, 100), listOf(100, 100))
        speak(s, 1000, 1800)
        assertEquals(idx("vrc.v_pp"), s.visemeAt(1550 * ms))   // 550 ms: second chunk, "m"
        assertEquals(LiveSpeech.AA, s.visemeAt(1650 * ms))
    }

    @Test fun mouthClosesInSilenceAndOpensWithSound() {
        val s = LiveSpeech(latencyMs = 0.0)
        s.onAlignment(0, 1, hello, starts, durs)
        speak(s, 1000, 1300)
        val open = FloatArray(FaceShapes.COUNT)
        val loud = s.mouthTargets(1200 * ms, open)
        assertTrue(loud > 0.5f)
        assertTrue(open[FaceShapes.JAW] > 0.1f)
        val shut = FloatArray(FaceShapes.COUNT)
        assertEquals(0f, s.mouthTargets(2000 * ms, shut), 1e-6f)   // nothing for 700 ms: closed
        assertEquals(0f, shut[FaceShapes.JAW], 1e-6f)
    }

    @Test fun withoutTimingsTheSoundShapesTheMouth() {
        fun shapeFor(front: Float, hiss: Float): FloatArray {
            val s = LiveSpeech(latencyMs = 0.0)
            var t = 1000L
            while (t < 1300) { s.onFrame(t * ms, 6000f, front, hiss); t += 10 }
            return FloatArray(FaceShapes.COUNT).also { s.mouthTargets(1250 * ms, it) }
        }
        val round = shapeFor(0.15f, 0.0f)
        val wide = shapeFor(0.75f, 0.0f)
        val hiss = shapeFor(0.85f, 0.75f)
        val unknown = shapeFor(-1f, 0.0f)
        assertTrue(round[idx("vrc.v_ou")] > 0.4f && round[LiveSpeech.AA] < 0.05f)
        assertTrue(wide[LiveSpeech.AA] > 0.3f && wide[idx("vrc.v_ou")] < 0.05f)
        assertTrue(hiss[idx("vrc.v_ss")] > 0.6f && hiss[FaceShapes.JAW] < wide[FaceShapes.JAW] / 3)
        assertTrue(unknown[LiveSpeech.AA] > 0.3f)   // no cues: opens with the sound, as before
    }

    @Test fun interruptionDropsWhatWasQueued() {
        val s = LiveSpeech(latencyMs = 0.0)
        s.onAlignment(0, 1, hello, starts, durs)
        s.onInterrupted()
        speak(s, 1000, 1300)
        assertEquals(-2, s.visemeAt(1150 * ms))
    }

    @Test fun rmsOfSixteenBitSamples() {
        val b = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN)
        listOf<Short>(1000, -1000, 1000, -1000).forEach { b.putShort(it) }
        b.flip()
        assertEquals(1000f, LiveSpeech.rms16(b, 4), 0.01f)
        assertEquals(0, b.position())
    }
}
