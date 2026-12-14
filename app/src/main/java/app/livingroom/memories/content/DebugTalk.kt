package app.livingroom.memories.content

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import app.livingroom.memories.BuildConfig

/**
 * Debug builds only: drives a conversation from adb, to test her answers and actions without a microphone.
 *
 *     adb shell am broadcast -a app.livingroom.memories.TALK --ez on true                     (start; false ends)
 *     adb shell am broadcast -a app.livingroom.memories.SAY --es text "come stand with me"     (typed line)
 *
 * Release builds register nothing.
 */
internal class DebugTalk(private val context: Context, onTalk: (on: Boolean?) -> Unit, onSay: (String) -> Unit) {
    private val receiver = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            when (i.action) {
                TALK -> onTalk(if (i.hasExtra("on")) i.getBooleanExtra("on", false) else null)
                SAY -> i.getStringExtra("text")?.takeIf { it.isNotBlank() }?.let(onSay)
            }
        }
    }
    private val registered = BuildConfig.DEBUG &&
        runCatching {
            context.registerReceiver(receiver, IntentFilter().apply { addAction(TALK); addAction(SAY) }, Context.RECEIVER_EXPORTED)
        }.isSuccess

    fun dispose() {
        if (registered) runCatching { context.unregisterReceiver(receiver) }
    }

    private companion object {
        const val TALK = "app.livingroom.memories.TALK"
        const val SAY = "app.livingroom.memories.SAY"
    }
}
