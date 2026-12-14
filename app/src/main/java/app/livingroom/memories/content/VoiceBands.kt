package app.livingroom.memories.content

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/**
 * Two mouth-shape cues read from grandma's live voice, for when no letter timings come with it
 * (the voice call sends none). Fed each decoded audio frame; looks at the last ~20-30 ms.
 *
 * - [front]: the 1.7-3 kHz band against the 1-1.7 kHz band (0..1). Spread vowels (a, e, i) put their second
 *   formant high, rounded ones (o, oo) and r, p, m low. On her recorded voice the medians were 0.71 and 0.18.
 * - [hiss]: the share of energy above 3 kHz (0..1): s, sh, ch. Medians 0.70 for those, about 0 for the rest.
 *
 * Audio thread only (not thread-safe). Tuned on her TTS voice with tools/agent/talk_test.mjs --dump.
 */
class VoiceBands {
    /** -1 until enough audio has arrived. */
    var front = -1f
        private set
    var hiss = 0f
        private set

    private var rate = 0
    private var n = 0
    private var ring = FloatArray(0)
    private var pos = 0
    private var filled = 0
    private var re = DoubleArray(0)
    private var im = DoubleArray(0)
    private var win = DoubleArray(0)

    /** One frame of 16-bit little-endian PCM ([frames] samples per channel, interleaved); uses channel 0. */
    fun feed(buf: ByteBuffer, frames: Int, channels: Int, sampleRate: Int) {
        if (sampleRate <= 0 || frames <= 0) return
        if (sampleRate != rate) setup(sampleRate)
        val b = buf.duplicate().order(ByteOrder.LITTLE_ENDIAN)
        val skip = (channels.coerceAtLeast(1) - 1) * 2
        for (k in 0 until frames) {
            if (b.remaining() < 2 + skip) break
            ring[pos] = b.short.toFloat()
            if (skip > 0) b.position(b.position() + skip)
            pos = (pos + 1) % n
            if (filled < n) filled++
        }
        if (filled < n) return
        for (i in 0 until n) { re[i] = ring[(pos + i) % n] * win[i]; im[i] = 0.0 }
        fft(re, im)
        val hz = rate.toDouble() / n
        var mid = 0.0; var f2 = 0.0; var hi = 0.0; var all = 1e-9
        for (k in 1..n / 2) {
            val f = k * hz
            if (f < 100 || f >= 8000) continue
            val p = re[k] * re[k] + im[k] * im[k]
            all += p
            when {
                f >= 3000 -> hi += p
                f >= 1700 -> f2 += p
                f >= 1000 -> mid += p
            }
        }
        front = (f2 / (mid + f2 + 1e-9)).toFloat()
        hiss = (hi / all).toFloat()
    }

    private fun setup(sampleRate: Int) {
        rate = sampleRate
        n = Integer.highestOneBit((sampleRate * 0.032).toInt().coerceAtLeast(64))
        ring = FloatArray(n); pos = 0; filled = 0
        re = DoubleArray(n); im = DoubleArray(n)
        win = DoubleArray(n) { 0.5 - 0.5 * cos(2 * PI * it / (n - 1)) }
        front = -1f; hiss = 0f
    }

    companion object {
        /** In-place radix-2 FFT; [re] and [im] have the same power-of-two size. */
        fun fft(re: DoubleArray, im: DoubleArray) {
            val n = re.size
            var j = 0
            for (i in 1 until n) {
                var bit = n shr 1
                while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
                j = j xor bit
                if (i < j) {
                    var t = re[i]; re[i] = re[j]; re[j] = t
                    t = im[i]; im[i] = im[j]; im[j] = t
                }
            }
            var len = 2
            while (len <= n) {
                val ang = -2 * PI / len
                val wr = cos(ang); val wi = sin(ang)
                var i = 0
                while (i < n) {
                    var cr = 1.0; var ci = 0.0
                    for (k in 0 until len / 2) {
                        val a = i + k; val b = a + len / 2
                        val xr = re[b] * cr - im[b] * ci
                        val xi = re[b] * ci + im[b] * cr
                        re[b] = re[a] - xr; im[b] = im[a] - xi
                        re[a] += xr; im[a] += xi
                        val nr = cr * wr - ci * wi
                        ci = cr * wi + ci * wr; cr = nr
                    }
                    i += len
                }
                len = len shl 1
            }
        }
    }
}
