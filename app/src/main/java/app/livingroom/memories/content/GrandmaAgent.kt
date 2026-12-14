package app.livingroom.memories.content

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import app.livingroom.memories.BuildConfig
import io.elevenlabs.ClientTool
import io.elevenlabs.ClientToolResult
import io.elevenlabs.ConversationClient
import io.elevenlabs.ConversationConfig
import io.elevenlabs.ConversationSession
import io.elevenlabs.models.ConversationMode
import io.elevenlabs.models.ConversationStatus
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** The loved one's profile and memories as the app holds them (on the device; demo: assets/family/grandma.json). */
class Family(val name: String, val about: String, val style: List<String>, val memories: List<Pair<String, String>>) {
    /** The agent's dynamic variables. tools/agent/make_agent.py builds the same text for tests: keep them in step. */
    fun vars(roomState: String): Map<String, Any> = mapOf(
        "name" to name,
        "about" to about,
        "style" to style.joinToString("\n") { "- $it" },
        "memories" to memories.joinToString("\n") { (title, text) -> "- $title: $text" },
        "room_state" to roomState,
    )

    companion object {
        fun load(context: Context, asset: String = "family/grandma.json"): Family {
            val o = JSONObject(context.assets.open(asset).bufferedReader().use { it.readText() })
            val st = o.getJSONArray("style")
            val ms = o.getJSONArray("memories")
            return Family(o.getString("name"), o.getString("about"),
                List(st.length()) { st.getString(it) },
                List(ms.length()) { ms.getJSONObject(it).let { m -> m.getString("title") to m.getString("text") } })
        }
    }
}

/**
 * A live voice conversation with grandma: her ElevenLabs agent hears the user, decides what to say and do,
 * and answers in her voice. Her brain is Meta's Muse behind our relay (relay/), with backups if it fails.
 * No API keys live in the app: it asks the relay for a short-lived conversation token with an app key.
 *
 * Her actions ([TOOLS]) run through [onAction] on the main thread; her mouth follows [speech].
 * [state] and [caption] are main-thread state: SDK callbacks are posted there.
 */
class GrandmaAgent(private val context: Context) {
    enum class State { OFF, CONNECTING, LISTENING, SPEAKING, FAILED }

    var state = State.OFF
        private set
    /** The last thing said, for the pad: "You: ..." or "Rose: ...". */
    var caption = ""
        private set
    val speech = LiveSpeech()
    /** Mouth-shape cues from her audio (the audio thread only). */
    private val bands = VoiceBands()
    /** Runs one of her actions (main thread) and says what happened; that text goes back to her brain. */
    var onAction: ((name: String, params: Map<String, Any>) -> String)? = null
    /** Called (main thread) whenever [state] or [caption] changes. */
    var onChange: (() -> Unit)? = null

    val active get() = state == State.CONNECTING || state == State.LISTENING || state == State.SPEAKING

    private val main = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var session: ConversationSession? = null
    private var family: Family? = null
    private var generation = 0

    /** Starts a conversation (main thread). [roomState] tells her where everyone is. */
    fun start(roomState: String) {
        if (active) return
        val gen = ++generation
        set(State.CONNECTING, "")
        scope.launch {
            try {
                val fam = family ?: withContext(Dispatchers.IO) { Family.load(context) }.also { family = it }
                val token = withContext(Dispatchers.IO) { fetchToken() }
                if (gen != generation) return@launch
                Log.i(TAG, "talk: token ok, starting session (${fam.memories.size} memories)")
                val s = ConversationClient.startSession(config(token, fam, roomState, gen), context.applicationContext)
                if (gen != generation) { runCatching { s.endSession() }; return@launch }
                session = s
            } catch (t: Throwable) {
                Log.e(TAG, "talk: could not start", t)
                if (gen == generation) set(State.FAILED, "")
            }
        }
    }

    /** Ends the conversation (main thread). */
    fun stop() {
        generation++
        val s = session
        session = null
        speech.onInterrupted()
        if (state != State.OFF) set(State.OFF, "")
        if (s != null) scope.launch { runCatching { s.endSession() } }
    }

    /** Tells her about something that happened in the room (not the user's words). */
    fun tell(update: String) {
        val s = session ?: return
        runCatching { s.sendContextualUpdate("Note about the room (not spoken by the person): $update") }.onFailure { Log.w(TAG, "talk: update failed", it) }
        Log.i(TAG, "talk: told '$update'")
    }

    /** Sends a typed line as if the user had said it (testing; a text box later). */
    fun say(text: String) {
        val s = session ?: return
        Log.i(TAG, "talk: typed '$text'")
        runCatching { s.sendUserMessage(text) }.onFailure { Log.w(TAG, "talk: typed line failed", it) }
    }

    fun dispose() {
        stop()
        scope.cancel()
    }

    private fun config(token: String, fam: Family, roomState: String, gen: Int) = ConversationConfig(
        conversationToken = token,
        dynamicVariables = fam.vars(roomState),
        clientTools = TOOLS.associateWith { name -> action(name) },
        onConnect = { id -> post(gen) { Log.i(TAG, "talk: connected $id"); set(State.LISTENING, caption) } },
        onStatusChange = { st ->
            post(gen) {
                Log.i(TAG, "talk: status $st")
                when (st) {
                    ConversationStatus.CONNECTED -> if (state == State.CONNECTING) set(State.LISTENING, caption)
                    ConversationStatus.DISCONNECTED -> if (active) { session = null; set(State.OFF, "") }
                    else -> {}
                }
            }
        },
        onModeChange = { mode ->
            post(gen) { if (active) set(if (mode == ConversationMode.SPEAKING) State.SPEAKING else State.LISTENING, caption) }
        },
        onUserTranscript = { text -> post(gen) { Log.i(TAG, "talk: you '$text'"); set(state, "You: $text") } },
        onAgentResponse = { text -> post(gen) { Log.i(TAG, "talk: her '$text'"); set(state, "${fam.name}: $text") } },
        onInterruption = { _ -> speech.onInterrupted() },
        onAudioFrame = { f ->
            bands.feed(f.audioData, f.numberOfFrames, f.channelCount, f.sampleRate)
            speech.onFrame(System.nanoTime(), LiveSpeech.rms16(f.audioData, f.numberOfFrames * f.channelCount), bands.front, bands.hiss)
        },
        onAudioAlignment = { a -> alignment(a) },
        onDisconnect = { d -> post(gen) { Log.i(TAG, "talk: disconnected (${d.reason})"); if (active) { session = null; set(if (d.reason == "error") State.FAILED else State.OFF, "") } } },
        onError = { code, msg -> Log.e(TAG, "talk: error $code $msg") },
    )

    private fun action(name: String) = object : ClientTool {
        override suspend fun execute(parameters: Map<String, Any>): ClientToolResult {
            val said = withContext(Dispatchers.Main) {
                runCatching { onAction?.invoke(name, parameters) ?: "Nothing happened." }
                    .getOrElse { Log.e(TAG, "talk: action $name failed", it); "That didn't work." }
            }
            Log.i(TAG, "talk: action $name $parameters -> $said")
            return ClientToolResult.success(said)
        }
    }

    /** Character timings for a chunk of her speech (SDK 0.13: a map; no response id, so chunks run on). */
    private fun alignment(a: Map<String, Any>) {
        val chars = (a["chars"] as? List<*>)?.map { it.toString() } ?: return
        val starts = (a["char_start_times_ms"] as? List<*>)?.map { (it as? Number)?.toInt() ?: 0 } ?: return
        val durs = (a["char_durations_ms"] as? List<*>)?.map { (it as? Number)?.toInt() ?: 0 } ?: return
        speech.onAlignment(System.nanoTime(), null, chars, starts, durs)
        if (alignChunks++ % 20 == 0) Log.i(TAG, "talk: timings chunk #$alignChunks (${chars.size} chars, ${starts.lastOrNull() ?: 0} ms)")
    }
    private var alignChunks = 0

    private fun post(gen: Int, block: () -> Unit) { main.post { if (gen == generation) block() } }

    private fun set(s: State, c: String) {
        if (s == state && c == caption) return
        state = s
        caption = c
        onChange?.invoke()
    }

    /** Asks the relay for a conversation token (blocking; call off the main thread). */
    private fun fetchToken(): String {
        check(BuildConfig.RELAY_URL.isNotBlank()) { "no relay configured (RELAY_URL in the secrets file at build time)" }
        val c = URL(BuildConfig.RELAY_URL.trimEnd('/') + "/eleven/token").openConnection() as HttpURLConnection
        try {
            c.connectTimeout = 8000
            c.readTimeout = 8000
            c.setRequestProperty("X-App-Key", BuildConfig.APP_KEY)
            val code = c.responseCode
            val body = (if (code in 200..299) c.inputStream else c.errorStream)?.bufferedReader()?.use { it.readText() }.orEmpty()
            check(code == 200) { "relay said $code: ${body.take(200)}" }
            return JSONObject(body).getString("token")
        } finally {
            c.disconnect()
        }
    }

    companion object {
        private const val TAG = "LivingRoom"
        /** Her actions, as the agent knows them (tools/agent/make_agent.py). */
        val TOOLS = listOf("walk_to", "sit_down", "stand_up", "look_at")
    }
}
