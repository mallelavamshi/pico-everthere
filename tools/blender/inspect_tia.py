import bpy, json
def run(**kw):
    out = {"objects": [], "armatures": {}, "actions": [a.name for a in bpy.data.actions]}
    for ob in bpy.data.objects:
        e = {"name": ob.name, "type": ob.type, "visible": ob.visible_get() if bpy.context.view_layer.objects.get(ob.name) else False,
             "hide_render": ob.hide_render, "parent": ob.parent.name if ob.parent else None}
        if ob.type == "MESH":
            me = ob.data
            e["verts"] = len(me.vertices); e["tris"] = sum(len(p.vertices) - 2 for p in me.polygons)
            e["mats"] = [m.name for m in me.materials if m]
            e["mods"] = [(m.type, m.name, getattr(m, "object", None).name if getattr(m, "object", None) else None) for m in ob.modifiers]
            if me.shape_keys:
                kb = me.shape_keys.key_blocks
                e["shape_keys_count"] = len(kb); e["shape_keys"] = [k.name for k in kb][:200]
            e["vgroups"] = len(ob.vertex_groups)
        out["objects"].append(e)
        if ob.type == "ARMATURE":
            arm = ob.data
            deform = [b.name for b in arm.bones if b.use_deform]
            out["armatures"][ob.name] = {"bones": len(arm.bones), "deform": len(deform), "deform_names": deform[:400],
                "collections": [c.name for c in arm.collections_all] if hasattr(arm, "collections_all") else None}
    out["collections"] = {c.name: [o.name for o in c.objects] for c in bpy.data.collections}
    out["collection_hidden"] = {c.name: (c.hide_render, c.hide_viewport) for c in bpy.data.collections}
    lc = {}
    def walk(l):
        for ch in l.children:
            lc[ch.name] = {"exclude": ch.exclude, "hide": ch.hide_viewport}
            walk(ch)
    walk(bpy.context.view_layer.layer_collection)
    out["layer_collections"] = lc
    return out

if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
