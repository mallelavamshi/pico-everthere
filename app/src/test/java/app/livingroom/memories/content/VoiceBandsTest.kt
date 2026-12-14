package app.livingroom.memories.content

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.sin

class VoiceBandsTest {
    /** [ms] of a sum of sine tones (Hz to amplitude), 16-bit, [channels] interleaved copies, in 10 ms frames. */
    private fun feed(v: VoiceBands, rate: Int, tones: Map<Double, Double>, ms: Int = 100, channels: Int = 1) {
        val frame = rate / 100
        var n = 0
        repeat(ms / 10) {
            val b = ByteBuffer.allocate(frame * channels * 2).order(ByteOrder.LITTLE_ENDIAN)
            repeat(frame) {
                val x = tones.entries.sumOf { (hz, a) -> a * sin(2 * PI * hz * n / rate) }
                repeat(channels) { b.putShort(x.toInt().toShort()) }
                n++
            }
            b.flip()
            v.feed(b, frame, channels, rate)
        }
    }

    @Test fun spreadVowelReadsFront() {
        val v = VoiceBands()
        feed(v, 48000, mapOf(500.0 to 6000.0, 2300.0 to 3000.0))
        assertTrue("front ${v.front}", v.front > 0.8f)
        assertTrue("hiss ${v.hiss}", v.hiss < 0.05f)
    }

    @Test fun roundVowelReadsBack() {
        val v = VoiceBands()
        feed(v, 16000, mapOf(400.0 to 6000.0, 1200.0 to 3000.0))
        assertTrue("front ${v.front}", v.front < 0.2f)
    }

    @Test fun hissReadsHigh() {
        val v = VoiceBands()
        feed(v, 24000, mapOf(5000.0 to 4000.0, 6500.0 to 4000.0, 300.0 to 800.0), channels = 2)
        assertTrue("hiss ${v.hiss}", v.hiss > 0.8f)
    }

    @Test fun unknownUntilEnoughAudio() {
        val v = VoiceBands()
        feed(v, 48000, mapOf(1000.0 to 3000.0), ms = 10)
        assertEquals(-1f, v.front, 0f)
    }

    @Test fun fftFindsATone() {
        val n = 64
        val re = DoubleArray(n) { sin(2 * PI * 5 * it / n) }
        val im = DoubleArray(n)
        VoiceBands.fft(re, im)
        val peak = (0..n / 2).maxByOrNull { re[it] * re[it] + im[it] * im[it] }
        assertEquals(5, peak)
    }
}
