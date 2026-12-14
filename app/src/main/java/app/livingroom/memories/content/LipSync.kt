package app.livingroom.memories.content

import android.content.Context
import org.json.JSONObject

/**
 * Blend-shape order shared by every avatar face mesh. It matches the glTF `targetNames`
 * written by tools/blender/tia_stage1_prep.py (Tia) and grandma_export.py (grandma), so index
 * access works even when the engine does not expose morph-target names. A mesh may carry extra
 * shapes after these (grandma has 8 ARKit eye-look shapes for gaze).
 */
object FaceShapes {
    val NAMES = listOf(
        "eyeBlinkLeft", "eyeBlinkRight", "jawOpen", "mouthSmileLeft", "mouthSmileRight", "browInnerUp",
        "vrc.v_sil", "vrc.v_pp", "vrc.v_ff", "vrc.v_th", "vrc.v_dd", "vrc.v_kk", "vrc.v_ch",
        "vrc.v_ss", "vrc.v_nn", "vrc.v_rr", "vrc.v_aa", "vrc.v_ee", "vrc.v_ih", "vrc.v_oh", "vrc.v_ou",
    )
    const val COUNT = 21
    const val BLINK_L = 0
    const val BLINK_R = 1
    const val JAW = 2
    const val SMILE_L = 3
    const val SMILE_R = 4
    const val BROW_UP = 5
    const val SIL = 6
    const val FIRST_VISEME = 7

    fun index(name: String): Int = NAMES.indexOf(name)
}

/** One pre-rendered line of speech plus its mouth timing (from tools/voice/build_lipsync.py). */
class VoiceLine(
    val id: String,
    val text: String,
    val durationMs: Int,
    private val cueStart: IntArray,
    private val cueEnd: IntArray,
    private val cueShape: IntArray,
    private val env: FloatArray,
    private val envHz: Int,
) {
    /** Loudness 0..1 at [ms], linearly interpolated. */
    fun envelope(ms: Double): Float {
        if (env.isEmpty() || ms < 0) return 0f
        val f = ms * envHz / 1000.0
        val i = f.toInt()
        if (i >= env.size - 1) return if (i < env.size) env[i] else 0f
        val t = (f - i).toFloat()
        return env[i] * (1 - t) + env[i + 1] * t
    }

    /** Blend-shape index of the viseme active at [ms], or -1. */
    fun visemeAt(ms: Double): Int {
        val m = ms.toInt()
        var lo = 0
        var hi = cueStart.size - 1
        var found = -1
        while (lo <= hi) {
            val mid = (lo + hi) ushr 1
            if (cueStart[mid] <= m) { found = mid; lo = mid + 1 } else hi = mid - 1
        }
        if (found < 0) return -1
        return if (m < cueEnd[found] + 60) cueShape[found] else -1
    }

    /**
     * Writes mouth targets for time [ms] into [out] (indices of [FaceShapes]); other entries
     * are left untouched.
     */
    fun mouthTargets(ms: Double, out: FloatArray) {
        val loud = envelope(ms)
        val shape = visemeAt(ms)
        if (shape >= FaceShapes.FIRST_VISEME) {
            out[shape] = (0.45f + 0.75f * loud).coerceAtMost(1.0f)
        }
        out[FaceShapes.JAW] = 0.30f * loud
    }

    companion object {
        fun loadAll(context: Context, asset: String = "voice/lipsync.json"): Map<String, VoiceLine> {
            val text = context.assets.open(asset).bufferedReader().use { it.readText() }
            val root = JSONObject(text)
            val hz = root.optInt("rate_env_hz", 50)
            val lines = root.getJSONObject("lines")
            val out = LinkedHashMap<String, VoiceLine>()
            for (key in lines.keys()) {
                val o = lines.getJSONObject(key)
                val cues = o.getJSONArray("cues")
                val n = cues.length()
                val s = IntArray(n)
                val e = IntArray(n)
                val sh = IntArray(n)
                for (i in 0 until n) {
                    val c = cues.getJSONArray(i)
                    s[i] = c.getInt(0)
                    e[i] = c.getInt(0) + c.getInt(1)
                    sh[i] = FaceShapes.index(c.getString(2))
                }
                val envJ = o.getJSONArray("env")
                val env = FloatArray(envJ.length()) { envJ.getDouble(it).toFloat() }
                out[key] = VoiceLine(key, o.getString("text"), o.getInt("duration_ms"), s, e, sh, env, hz)
            }
            return out
        }
    }
}
