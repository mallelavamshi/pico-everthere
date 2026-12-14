package app.livingroom.memories.content

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * What the room build measured (tools/blender/vh_build.py writes it beside vh_room.glb): the floor tiles
 * the user can step to and the chair they can sit in, in the room's own coordinates.
 */
internal class RoomLayout(val tile: Double, val walk: List<Pair<Double, Double>>, val chair: ChairSpot?) {

    companion object {
        fun load(context: Context, asset: String): RoomLayout? = runCatching {
            val o = JSONObject(context.assets.open(asset).bufferedReader().use { it.readText() })
            val walk = o.getJSONArray("walk").let { a ->
                (0 until a.length()).map { a.getJSONArray(it).let { p -> p.getDouble(0) to p.getDouble(1) } }
            }
            val chair = o.optJSONObject("chair")?.let { c ->
                ChairSpot(c.getJSONArray("seat").v3(), c.getDouble("facing_deg"),
                    c.getJSONArray("box_center").v3(), c.getJSONArray("box_size").v3())
            }
            RoomLayout(o.optDouble("tile", 0.5), walk, chair)
        }.getOrNull()

        private fun JSONArray.v3() = V3d(getDouble(0), getDouble(1), getDouble(2))
    }
}
