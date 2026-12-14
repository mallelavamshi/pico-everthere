package app.livingroom.memories.content

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Mouth movement for grandma's live voice (the conversation agent). Two things come with her audio:
 * - decoded audio frames, in step with playback: how loud she is right now (jaw, and when the mouth closes);
 * - character timings for each chunk of a response, sent ahead of playback: which letter she is on (mouth shape).
 * A response's chunks play back to back from the moment its sound starts (an onset after a pause).
 * The voice call sends no timings, so frames can also carry [VoiceBands] cues (round, wide or hissing sound),
 * which shape the mouth when no timings cover the moment.
 *
 * The audio thread calls [onFrame], [onAlignment] and [onInterrupted]; the main thread reads
 * [mouthTargets]. They share one lock. Times are System.nanoTime() values passed in, so tests can drive it.
 */
class LiveSpeech(private val latencyMs: Double = LATENCY_MS) {

    private class Chunk(val chars: List<String>, val start: IntArray, val dur: IntArray) {
        val lengthMs = if (start.isEmpty()) 0 else (start.indices).maxOf { start[it] + dur[it] }
    }

    private class Response(val id: Int?) {
        val chunks = ArrayList<Chunk>()
        var startNs = -1L
        var lengthMs = 0
        fun endNs() = startNs + (lengthMs + END_SLACK_MS) * 1_000_000L
    }

    private val lock = Any()
    private val responses = ArrayDeque<Response>()
    private val envT = LongArray(RING)
    private val envV = FloatArray(RING)
    private val frontV = FloatArray(RING)
    private val hissV = FloatArray(RING)
    private var envHead = 0
    private var envCount = 0
    private var peak = MIN_PEAK
    private var lastLoudNs = Long.MIN_VALUE / 4
    private var lastOnsetNs = -1L

    /**
     * One decoded frame of her audio, as its RMS level (16-bit sample units), arriving at [nowNs],
     * with its [VoiceBands] cues ([front] -1: unknown).
     */
    fun onFrame(nowNs: Long, rms: Float, front: Float = -1f, hiss: Float = 0f) = synchronized(lock) {
        peak = max(max(rms, MIN_PEAK), peak * PEAK_DECAY)
        val loud = ((rms - NOISE) / (peak * 0.8f - NOISE)).coerceIn(0f, 1f)
        envT[envHead] = nowNs
        envV[envHead] = loud
        frontV[envHead] = front
        hissV[envHead] = hiss
        envHead = (envHead + 1) % RING
        if (envCount < RING) envCount++
        if (rms > max(NOISE * 2, peak * 0.08f)) {
            if (nowNs - lastLoudNs > GAP_NS) onset(nowNs)
            lastLoudNs = nowNs
        }
    }

    /** Character timings for one chunk of response [eventId], received at [nowNs]. */
    fun onAlignment(nowNs: Long, eventId: Int?, chars: List<String>, startsMs: List<Int>, dursMs: List<Int>) = synchronized(lock) {
        val n = minOf(chars.size, startsMs.size, dursMs.size)
        if (n == 0) return@synchronized
        val chunk = Chunk(chars.take(n), IntArray(n) { startsMs[it] }, IntArray(n) { dursMs[it] })
        var r = responses.lastOrNull()?.takeIf { it.id == eventId && (it.startNs < 0 || nowNs < it.endNs()) }
        if (r == null) {
            r = Response(eventId)
            responses.addLast(r)
            // her sound already started before its timings arrived
            if (lastOnsetNs >= 0 && nowNs - lastOnsetNs < LATE_ALIGN_NS) { r.startNs = lastOnsetNs; lastOnsetNs = -1 }
        }
        r.chunks += chunk
        r.lengthMs += chunk.lengthMs
        while (responses.size > 8) responses.removeFirst()
    }

    /** The user cut her off: whatever was queued will not be played. */
    fun onInterrupted() = synchronized(lock) {
        responses.clear()
        lastOnsetNs = -1
    }

    private fun onset(nowNs: Long) {
        val r = responses.firstOrNull { it.startNs < 0 }
        if (r != null) r.startNs = nowNs else lastOnsetNs = nowNs
    }

    /** How loud her voice is (0..1) at [nowNs], allowing for output latency. */
    fun loudness(nowNs: Long): Float = synchronized(lock) { envelopeAt(nowNs - (latencyMs * 1e6).toLong()) }

    /** The blend-shape index (FaceShapes) of the letter she is saying at [nowNs], or -1. */
    fun visemeAt(nowNs: Long): Int = synchronized(lock) { visemeAtLocked(nowNs - (latencyMs * 1e6).toLong()) }

    /**
     * Writes mouth targets for [nowNs] into [out] (FaceShapes indices); other entries are left alone.
     * Returns her loudness (0..1).
     */
    fun mouthTargets(nowNs: Long, out: FloatArray): Float {
        val t = nowNs - (latencyMs * 1e6).toLong()
        val (loud, shape) = synchronized(lock) { envelopeAt(t) to visemeAtLocked(t) }
        if (loud < 0.04f) return loud
        if (shape >= FaceShapes.FIRST_VISEME) {
            out[shape] = (0.45f + 0.75f * loud).coerceAtMost(1f)
            out[FaceShapes.JAW] = 0.30f * loud
        } else if (shape == -2) {
            // no timings: shape the mouth from the sound itself (round, wide or hissing), opening with loudness
            val (front, hiss) = synchronized(lock) { cuesAt(t) }
            val s = smooth(HISS_LO, HISS_HI, hiss)
            val round = if (front < 0f) 0f else (1f - smooth(FRONT_LO, FRONT_HI, front)) * (1f - s)
            val wide = (1f - s - round).coerceAtLeast(0f)
            out[SS] = s * (0.45f + 0.40f * loud)
            out[OU] = round * (0.25f + 0.45f * loud)
            out[OH] = round * 0.30f * loud
            out[AA] = wide * 0.50f * loud
            out[EE] = wide * 0.15f * loud
            out[FaceShapes.JAW] = loud * (0.40f * wide + 0.28f * round + 0.08f * s)
        } else {
            out[FaceShapes.JAW] = 0.20f * loud
        }
        return loud
    }

    private fun envelopeAt(t: Long): Float {
        if (envCount == 0) return 0f
        for (k in 1..envCount) {
            val i = (envHead - k + RING) % RING
            if (envT[i] <= t) return if (t - envT[i] > STALE_NS) 0f else envV[i]
        }
        return 0f
    }

    /** Average [VoiceBands] cues (front, hiss) of the frames in the [CUE_NS] before [t]; front -1 if none. */
    private fun cuesAt(t: Long): Pair<Float, Float> {
        var f = 0f; var h = 0f; var nf = 0; var nh = 0
        for (k in 1..envCount) {
            val i = (envHead - k + RING) % RING
            if (envT[i] > t) continue
            if (t - envT[i] > CUE_NS) break
            if (frontV[i] >= 0f) { f += frontV[i]; nf++ }
            h += hissV[i]; nh++
        }
        return (if (nf > 0) f / nf else -1f) to (if (nh > 0) h / nh else 0f)
    }

    /** -1: between words; -2: no timings cover this moment. */
    private fun visemeAtLocked(t: Long): Int {
        val r = responses.lastOrNull { it.startNs in 0..t } ?: return -2
        var ms = (t - r.startNs) / 1e6
        if (ms > r.lengthMs + END_SLACK_MS) return -2
        for (c in r.chunks) {
            if (ms < c.lengthMs) {
                for (i in c.chars.indices) if (ms >= c.start[i] && ms < c.start[i] + c.dur[i]) return viseme(c.chars, i)
                return -1
            }
            ms -= c.lengthMs
        }
        return -1
    }

    companion object {
        /** Playback runs this far (ms) behind the frames we are handed. */
        const val LATENCY_MS = 120.0
        private const val RING = 256
        private const val MIN_PEAK = 1500f
        private const val NOISE = 120f
        private const val PEAK_DECAY = 0.9995f
        /** A pause this long (ns) before sound counts as the start of a new response. */
        private const val GAP_NS = 400_000_000L
        private const val LATE_ALIGN_NS = 1_500_000_000L
        private const val STALE_NS = 80_000_000L
        private const val END_SLACK_MS = 400
        /** Sound cues are averaged over this long (ns). */
        private const val CUE_NS = 40_000_000L
        // VoiceBands thresholds (her voice: round ~0.18, wide ~0.71 front; hiss ~0.7 vs ~0)
        private const val FRONT_LO = 0.25f
        private const val FRONT_HI = 0.60f
        private const val HISS_LO = 0.22f
        private const val HISS_HI = 0.50f

        private fun smooth(lo: Float, hi: Float, x: Float): Float {
            val k = ((x - lo) / (hi - lo)).coerceIn(0f, 1f)
            return k * k * (3 - 2 * k)
        }

        val AA = FaceShapes.index("vrc.v_aa")
        private val EE = FaceShapes.index("vrc.v_ee")
        private val IH = FaceShapes.index("vrc.v_ih")
        private val OH = FaceShapes.index("vrc.v_oh")
        private val OU = FaceShapes.index("vrc.v_ou")
        private val PP = FaceShapes.index("vrc.v_pp")
        private val FF = FaceShapes.index("vrc.v_ff")
        private val TH = FaceShapes.index("vrc.v_th")
        private val DD = FaceShapes.index("vrc.v_dd")
        private val KK = FaceShapes.index("vrc.v_kk")
        private val CH = FaceShapes.index("vrc.v_ch")
        private val SS = FaceShapes.index("vrc.v_ss")
        private val NN = FaceShapes.index("vrc.v_nn")
        private val RR = FaceShapes.index("vrc.v_rr")

        /** Mouth shape for the letter at [i] (English spelling, a rough guide), or -1 for spaces and punctuation. */
        fun viseme(chars: List<String>, i: Int): Int {
            val c = chars[i].lowercase().firstOrNull() ?: return -1
            val next = chars.getOrNull(i + 1)?.lowercase()?.firstOrNull()
            val prev = chars.getOrNull(i - 1)?.lowercase()?.firstOrNull()
            return when (c) {
                'a' -> AA
                'e' -> EE
                'i', 'y' -> IH
                'o' -> OH
                'u', 'w' -> OU
                'p', 'b', 'm' -> PP
                'f', 'v' -> FF
                't' -> if (next == 'h') TH else DD
                'd' -> DD
                'h' -> when (prev) { 't' -> TH; 's', 'c' -> CH; else -> -1 }
                'n', 'l' -> NN
                'k', 'g', 'q', 'x' -> KK
                'c' -> if (next == 'h') CH else KK
                'j' -> CH
                's' -> if (next == 'h') CH else SS
                'z' -> SS
                'r' -> RR
                else -> -1
            }
        }

        /** RMS of [samples] little-endian 16-bit samples from [buf] (its position is left unchanged). */
        fun rms16(buf: ByteBuffer, samples: Int): Float {
            val b = buf.duplicate().order(ByteOrder.LITTLE_ENDIAN)
            val n = minOf(samples, b.remaining() / 2)
            if (n <= 0) return 0f
            var sum = 0.0
            for (k in 0 until n) { val s = b.short.toDouble(); sum += s * s }
            return sqrt(sum / n).toFloat()
        }
    }
}
