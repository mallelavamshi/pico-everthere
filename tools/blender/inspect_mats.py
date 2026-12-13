import bpy, json
VIS = ["BootHeel","Fem-A2__Whl_BY_Tia.Blender","Fem-A__Head_C_Eyes","Fem-A__Head_C_Teeth_Bottom","Fem-A__Head_C_Teeth_Top","Fem-A__Head_C_Tia.brow","Fem-A__Head_C_Tia.lashb","Fem-A__Head_C_Tia.lasht","Fem-A__Head_C_Tongue","Fem-A_Fot_Ac_SockPant_01","Fem-A_Hair-21A_Ponytail_A_Head","Fem-A_Hair-21A_Ponytail_E","Fem-A_Hair-21A_Ponytail_F_Front_L","Fem-A_Hair-21A_Ponytail_G_Front_R","Fem-A_Hair-21A_Ponytail_H_Bun","Fem-A_Hair-21A_Ponytail_H_Front_nodangle_L","Fem-A_Hair-21A_Ponytail_I_Front_nodangle_R","Fem-A_Pl-Skirt2high.001","Fem-A_Top_Ac_Coat2","Fem-A_Top_AC_Coat2b","Fem-A_Top_Ac_Scarf","Panty_cover.001"]
def upstream(sock, depth=0):
    if not sock.is_linked or depth > 6: return None
    l = sock.links[0]; n = l.from_node
    d = {"node": n.type, "name": n.name}
    if n.type == "TEX_IMAGE" and n.image: d["image"] = n.image.name; d["size"] = list(n.image.size); d["cs"] = n.image.colorspace_settings.name
    if n.type == "GROUP": d["group"] = n.node_tree.name if n.node_tree else None
    ins = [i for i in n.inputs if i.is_linked]
    if ins and n.type != "TEX_IMAGE": d["in"] = {i.name: upstream(i, depth+1) for i in ins[:3]}
    return d
def run():
    out = {}
    mats = set()
    for n in VIS:
        ob = bpy.data.objects[n]
        for m in ob.data.materials:
            if m: mats.add(m.name)
    for mn in sorted(mats):
        m = bpy.data.materials[mn]
        nt = m.node_tree
        outn = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output] or [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
        surf = upstream(outn[0].inputs["Surface"]) if outn else None
        out[mn] = {"surface": surf, "blend": getattr(m, "surface_render_method", None), "groups": [n.node_tree.name for n in nt.nodes if n.type == "GROUP" and n.node_tree]}
    nodes_mods = {}
    for n in VIS:
        ob = bpy.data.objects[n]
        for md in ob.modifiers:
            if md.type == "NODES": nodes_mods[n] = md.node_group.name if md.node_group else None
    out["_nodes_mods"] = nodes_mods
    return out
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
