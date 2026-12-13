"""Stage 1: prepare Tia for real-time export (materials, shape keys, hair, cleanup)."""
import bpy, bmesh, json, os, sys
import numpy as np

SRC_DIR = r"V:\PICO\assets-src\tia\raw\Blender"
TEX_OUT = r"V:\PICO\assets-src\tia\tex_small"
OUT_BLEND = r"V:\PICO\assets-src\tia\work\tia_stage1.blend"
RIG = "Fem-A_Tia_RIG"
VIS = ["BootHeel","Fem-A2__Whl_BY_Tia.Blender","Fem-A__Head_C_Eyes","Fem-A__Head_C_Teeth_Bottom","Fem-A__Head_C_Teeth_Top",
       "Fem-A__Head_C_Tia.brow","Fem-A__Head_C_Tia.lashb","Fem-A__Head_C_Tia.lasht","Fem-A__Head_C_Tongue","Fem-A_Fot_Ac_SockPant_01",
       "Fem-A_Hair-21A_Ponytail_A_Head","Fem-A_Hair-21A_Ponytail_E","Fem-A_Hair-21A_Ponytail_F_Front_L","Fem-A_Hair-21A_Ponytail_G_Front_R",
       "Fem-A_Hair-21A_Ponytail_H_Bun","Fem-A_Hair-21A_Ponytail_H_Front_nodangle_L","Fem-A_Hair-21A_Ponytail_I_Front_nodangle_R",
       "Fem-A_Pl-Skirt2high.001","Fem-A_Top_Ac_Coat2","Fem-A_Top_AC_Coat2b","Fem-A_Top_Ac_Scarf","Panty_cover.001"]
KEEP_SK = ["vrc.v_sil","vrc.v_pp","vrc.v_ff","vrc.v_th","vrc.v_dd","vrc.v_kk","vrc.v_ch","vrc.v_ss","vrc.v_nn","vrc.v_rr",
           "vrc.v_aa","vrc.v_ee","vrc.v_ih","vrc.v_oh","vrc.v_ou","eyeBlinkLeft","eyeBlinkRight","mouthSmileLeft","mouthSmileRight","browInnerUp","jawOpen"]
# texture sizes (longest edge)
SIZE_BASE = {"Top_Tia01A_M": 2048}
DEFAULT_BASE, NORMAL_SIZE, ALPHA_SIZE = 1024, 1024, 512
ROUGH = {"Top_Tia01A_M": 0.55, "Hed_Hair-21A_Ponytail02_M": 0.5, "Hed_Eye_M": 0.25, "Hed_Tet01_M": 0.3, "Fot_Ac_BootM01_M": 0.5}
log = {}

def inp(node, ident):
    return next(i for i in node.inputs if i.identifier == ident)

def resolve(sock, depth=0):
    if sock is None or not sock.is_linked or depth > 8: return None
    n = sock.links[0].from_node
    if n.type == "TEX_IMAGE": return n.image
    if n.type == "MIX":
        f = inp(n, "Factor_Float")
        fac = 0.0 if f.is_linked else f.default_value
        a, b = inp(n, "A_Color"), inp(n, "B_Color")
        first, second = (a, b) if fac <= 0.5 else (b, a)
        return resolve(first, depth+1) or resolve(second, depth+1)
    if n.type == "HUE_SAT": return resolve(n.inputs["Color"], depth+1)
    if n.type == "NORMAL_MAP": return resolve(n.inputs["Color"], depth+1)
    for i in n.inputs:
        if i.is_linked:
            r = resolve(i, depth+1)
            if r: return r
    return None

def find_bsdf(mat):
    nt = mat.node_tree
    out = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output] or [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
    def walk(sock, d=0):
        if not sock.is_linked or d > 5: return None
        n = sock.links[0].from_node
        if n.type == "BSDF_PRINCIPLED": return n
        for i in n.inputs:
            if i.is_linked:
                r = walk(i, d+1)
                if r: return r
    return walk(out[0].inputs["Surface"]) if out else None

def small(img, size, name, fmt, noncolor=False):
    if img is None: return None
    ext = ".jpg" if fmt == "JPEG" else ".png"
    path = os.path.join(TEX_OUT, name + ext)
    if not os.path.exists(path):
        src = img.copy()
        w, h = src.size
        if w == 0: 
            bpy.data.images.remove(src); return None
        s = min(1.0, size / max(w, h))
        src.scale(max(1, int(w * s)), max(1, int(h * s)))
        src.file_format = fmt
        src.filepath_raw = path
        src.save(filepath=path, quality=88)
        bpy.data.images.remove(src)
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor: im.colorspace_settings.name = "Non-Color"
    return im

def composite_alpha(base_img, alpha_img, name, size):
    path = os.path.join(TEX_OUT, name + ".png")
    if not os.path.exists(path):
        b = base_img.copy(); b.scale(size, size)
        a = alpha_img.copy(); a.scale(size, size)
        pb = np.empty(size * size * 4, dtype=np.float32); b.pixels.foreach_get(pb)
        pa = np.empty(size * size * 4, dtype=np.float32); a.pixels.foreach_get(pa)
        pb = pb.reshape(-1, 4); pa = pa.reshape(-1, 4)
        pb[:, 3] = pa[:, 0]
        out = bpy.data.images.new(name, size, size, alpha=True)
        out.pixels.foreach_set(pb.ravel())
        out.file_format = "PNG"; out.filepath_raw = path; out.save()
        for im in (b, a, out): bpy.data.images.remove(im)
    return bpy.data.images.load(path, check_existing=True)

def simplify_material(mat):
    bsdf = find_bsdf(mat)
    if bsdf is None: return None, "no-bsdf"
    base = resolve(bsdf.inputs["Base Color"])
    normal = resolve(bsdf.inputs["Normal"])
    alpha = resolve(bsdf.inputs["Alpha"])
    base_col = list(bsdf.inputs["Base Color"].default_value)
    safe = mat.name.replace(".", "_").replace(" ", "_")
    new = bpy.data.materials.new("RT_" + mat.name)
    nt = new.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Metallic"].default_value = 0.0
    p.inputs["Roughness"].default_value = ROUGH.get(mat.name, 0.85)
    info = {"base": base.name if base else None, "normal": normal.name if normal else None, "alpha": alpha.name if alpha else None}
    if base is not None and alpha is not None:
        im = composite_alpha(base, alpha, safe + "_baseA", 1024 if "Hair" in mat.name else ALPHA_SIZE)
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = im
        nt.links.new(t.outputs["Color"], p.inputs["Base Color"])
        rnd = nt.nodes.new("ShaderNodeMath"); rnd.operation = "ROUND"
        nt.links.new(t.outputs["Alpha"], rnd.inputs[0]); nt.links.new(rnd.outputs[0], p.inputs["Alpha"])
        new.surface_render_method = "DITHERED"
    elif base is not None:
        im = small(base, SIZE_BASE.get(mat.name, DEFAULT_BASE), safe + "_base", "JPEG")
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = im
        nt.links.new(t.outputs["Color"], p.inputs["Base Color"])
    else:
        p.inputs["Base Color"].default_value = base_col
    if normal is not None and mat.name not in ("Hed_Las01_M", "Hed_Brow_M", "Hed_Hair-21A_Ponytail02_M"):
        im = small(normal, NORMAL_SIZE, safe + "_nrm", "JPEG", noncolor=True)
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = im
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(t.outputs["Color"], nm.inputs["Color"]); nt.links.new(nm.outputs["Normal"], p.inputs["Normal"])
    return new, info

def trim_shape_keys(ob):
    me = ob.data
    if not me.shape_keys: return 0
    kbs = me.shape_keys.key_blocks
    n = len(me.vertices)
    co = {kb.name: np.empty(n * 3, dtype=np.float32) for kb in kbs}
    for kb in kbs: kb.data.foreach_get("co", co[kb.name])
    basis = kbs[0].name
    acc = np.zeros(n * 3, dtype=np.float32)
    for kb in kbs[1:]:
        if kb.name not in KEEP_SK and not kb.mute and abs(kb.value) > 1e-6:
            rel = kb.relative_key.name
            acc += (co[kb.name] - co[rel]) * kb.value
    if np.any(acc):
        for kb in kbs:
            if kb.name == basis or kb.name in KEEP_SK:
                kb.data.foreach_set("co", co[kb.name] + acc)
    for kb in list(kbs)[::-1]:
        if kb.name != basis and kb.name not in KEEP_SK:
            ob.shape_key_remove(kb)
    if len(me.shape_keys.key_blocks) == 1:
        ob.shape_key_remove(me.shape_keys.key_blocks[0])
        return 0
    for kb in me.shape_keys.key_blocks: kb.value = 0.0
    return len(me.shape_keys.key_blocks) - 1

def bake_hair_to_head(ob, rig):
    for m in ob.modifiers:
        if m.type == "SUBSURF": m.show_viewport = m.show_render = False
    dg = bpy.context.evaluated_depsgraph_get()
    oe = ob.evaluated_get(dg)
    newme = bpy.data.meshes.new_from_object(oe, preserve_all_data_layers=False, depsgraph=dg)
    mw = ob.matrix_world.copy()
    old = ob.data
    ob.modifiers.clear()
    ob.data = newme
    ob.vertex_groups.clear()
    vg = ob.vertex_groups.new(name="head.x")
    vg.add(list(range(len(newme.vertices))), 1.0, "REPLACE")
    ob.parent = rig; ob.parent_type = "OBJECT"
    ob.matrix_world = mw
    m = ob.modifiers.new("Armature", "ARMATURE"); m.object = rig
    return len(newme.polygons)

def remove_material_faces(ob, matname):
    me = ob.data
    idx = [i for i, m in enumerate(me.materials) if m and m.name == matname]
    if not idx: return 0
    bm = bmesh.new(); bm.from_mesh(me)
    faces = [f for f in bm.faces if f.material_index in idx]
    nf = len(faces)
    bmesh.ops.delete(bm, geom=faces, context="FACES_ONLY")
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me); bm.free()
    return nf

def run():
    bpy.ops.file.make_paths_absolute()
    rig = bpy.data.objects[RIG]
    # rest-ish pose for evaluation
    for pb in rig.pose.bones:
        pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.rotation_euler = (0, 0, 0); pb.scale = (1, 1, 1)
    bpy.context.view_layer.update()
    # 1. hair
    hair_tris = {}
    for n in VIS:
        if n.startswith("Fem-A_Hair-21A"):
            hair_tris[n] = bake_hair_to_head(bpy.data.objects[n], rig)
    log["hair_polys"] = hair_tris
    # 2. modifiers + shape keys
    sk = {}
    for n in VIS:
        ob = bpy.data.objects[n]
        for m in list(ob.modifiers):
            if m.type in ("SUBSURF", "NODES"): ob.modifiers.remove(m)
        sk[n] = trim_shape_keys(ob)
        # smooth shading
        ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons))
    log["shape_keys_kept"] = sk
    # 3. cornea
    log["cornea_faces_removed"] = remove_material_faces(bpy.data.objects["Fem-A__Head_C_Eyes"], "Hed_clr_M")
    # 4. materials
    mats = {}
    cache = {}
    for n in VIS:
        ob = bpy.data.objects[n]
        for i, slot in enumerate(ob.material_slots):
            m = slot.material
            if not m: continue
            if m.name not in cache:
                cache[m.name] = simplify_material(m)
            new, info = cache[m.name]
            if new is not None: ob.material_slots[i].material = new
            mats[m.name] = info
    log["materials"] = mats
    # 5. remove orphan materials (old ones stay until purge)
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND, compress=False)
    log["saved"] = OUT_BLEND
    return log

if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
