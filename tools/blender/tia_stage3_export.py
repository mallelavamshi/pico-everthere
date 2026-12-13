"""Stage 3: bake the Auto-Rig Pro clips onto a clean deform-only game skeleton and export GLB.

Output: V:\PICO\assets-src\tia\out\tia.glb  (skeleton "Tia", clips named after the source actions)
"""
import bpy, json, math, os, sys
from mathutils import Matrix, Vector, Quaternion

IN_BLEND = r"V:\PICO\assets-src\tia\work\tia_stage2.blend"
OUT_BLEND = r"V:\PICO\assets-src\tia\work\tia_stage3.blend"
OUT_GLB = r"V:\PICO\assets-src\tia\out\tia.glb"
SRC_RIG = "Fem-A_Tia_RIG"
CLIPS = ["stand_idle", "walk", "sit_down", "sit_idle", "sit_talk", "stand_up"]
VIS = ["BootHeel","Fem-A2__Whl_BY_Tia.Blender","Fem-A__Head_C_Eyes","Fem-A__Head_C_Teeth_Bottom","Fem-A__Head_C_Teeth_Top",
       "Fem-A__Head_C_Tia.brow","Fem-A__Head_C_Tia.lashb","Fem-A__Head_C_Tia.lasht","Fem-A__Head_C_Tongue","Fem-A_Fot_Ac_SockPant_01",
       "Fem-A_Hair-21A_Ponytail_A_Head","Fem-A_Hair-21A_Ponytail_E","Fem-A_Hair-21A_Ponytail_F_Front_L","Fem-A_Hair-21A_Ponytail_G_Front_R",
       "Fem-A_Hair-21A_Ponytail_H_Bun","Fem-A_Hair-21A_Ponytail_H_Front_nodangle_L","Fem-A_Hair-21A_Ponytail_I_Front_nodangle_R",
       "Fem-A_Pl-Skirt2high.001","Fem-A_Top_Ac_Coat2","Fem-A_Top_AC_Coat2b","Fem-A_Top_Ac_Scarf","Panty_cover.001"]
RENAME = {"Fem-A2__Whl_BY_Tia.Blender": "Tia_Body", "Fem-A__Head_C_Eyes": "Tia_Eyes", "Fem-A__Head_C_Teeth_Bottom": "Tia_TeethBottom",
          "Fem-A__Head_C_Teeth_Top": "Tia_TeethTop", "Fem-A__Head_C_Tia.brow": "Tia_Brows", "Fem-A__Head_C_Tia.lashb": "Tia_LashesBottom",
          "Fem-A__Head_C_Tia.lasht": "Tia_LashesTop", "Fem-A__Head_C_Tongue": "Tia_Tongue"}
log = {}

def preorder(bones):
    out = []
    def rec(b):
        out.append(b)
        for c in b.children:
            rec(c)
    for b in bones:
        if b.parent is None:
            rec(b)
    return out

def build_skeleton(src):
    deform = [b for b in preorder(src.data.bones) if b.use_deform]
    dnames = {b.name for b in deform}
    parent_of = {}
    placed = []
    for b in deform:
        p = b.parent
        while p is not None and p.name not in dnames:
            p = p.parent
        if p is None and placed:
            best, score = None, 1e9
            for c in placed:
                s = min((c.tail_local - b.head_local).length, (c.head_local - b.head_local).length + 0.02)
                if s < score:
                    best, score = c, s
            p = best
        parent_of[b.name] = p.name if p is not None else None
        placed.append(b)
    arm = bpy.data.armatures.new("Tia")
    skel = bpy.data.objects.new("Tia", arm)
    bpy.context.scene.collection.objects.link(skel)
    bpy.context.view_layer.objects.active = skel
    with bpy.context.temp_override(active_object=skel, object=skel, selected_objects=[skel]):
        bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    for b in deform:
        e = eb.new(b.name)
        e.head = b.head_local
        e.tail = b.tail_local
        e.align_roll(b.matrix_local.col[2].to_3d())
        e.use_deform = True
        e.use_connect = False
    for b in deform:
        pn = parent_of[b.name]
        if pn:
            eb[b.name].parent = eb[pn]
    with bpy.context.temp_override(active_object=skel, object=skel, selected_objects=[skel]):
        bpy.ops.object.mode_set(mode="OBJECT")
    roots = [b.name for b in arm.bones if b.parent is None]
    log["skeleton"] = {"bones": len(arm.bones), "roots": roots}
    return skel, [b.name for b in deform], parent_of

def bake(src, skel, names, parent_of):
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    rest = {n: skel.data.bones[n].matrix_local.copy() for n in names}
    rest_local = {}
    for n in names:
        p = parent_of[n]
        rest_local[n] = (rest[p].inverted() @ rest[n]) if p else rest[n]
    rest_local_inv = {n: m.inverted() for n, m in rest_local.items()}
    skel.animation_data_create()
    baked = {}
    for clip in CLIPS:
        sact = bpy.data.actions["src_" + clip]
        for pb in src.pose.bones:
            pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.rotation_euler = (0, 0, 0); pb.scale = (1, 1, 1)
        src.animation_data.action = sact
        f0, f1 = int(sact.frame_range[0]), int(sact.frame_range[1])
        frames = list(range(f0, f1 + 1))
        data = {n: {"loc": [], "rot": [], "scl": []} for n in names}
        for f in frames:
            sc.frame_set(f)
            se = src.evaluated_get(dg)
            P = {n: se.pose.bones[n].matrix.copy() for n in names}
            for n in names:
                p = parent_of[n]
                local = (P[p].inverted() @ P[n]) if p else P[n]
                basis = rest_local_inv[n] @ local
                l, r, s = basis.decompose()
                prev = data[n]["rot"][-1] if data[n]["rot"] else None
                if prev is not None and prev.dot(r) < 0:
                    r = -r
                data[n]["loc"].append(l); data[n]["rot"].append(r); data[n]["scl"].append(s)
        act = bpy.data.actions.new(clip)
        act.use_fake_user = True
        skel.animation_data.action = act
        for n in names:
            d = data[n]
            for path, key, size in (("location", "loc", 3), ("rotation_quaternion", "rot", 4), ("scale", "scl", 3)):
                vals = d[key]
                for i in range(size):
                    fc = act.fcurve_ensure_for_datablock(skel, f'pose.bones["{n}"].{path}', index=i, group_name=n)
                    fc.keyframe_points.add(len(frames))
                    co = []
                    for fi, v in zip(frames, vals):
                        co += [float(fi - f0), float(v[i])]
                    fc.keyframe_points.foreach_set("co", co)
                    fc.update()
        baked[clip] = len(frames)
    skel.animation_data.action = bpy.data.actions["stand_idle"]
    for pb in skel.pose.bones:
        pb.rotation_mode = "QUATERNION"
    log["baked_frames"] = baked

def rebind_meshes(skel, src):
    kept = []
    for n in VIS:
        ob = bpy.data.objects[n]
        mw = ob.matrix_world.copy()
        for m in ob.modifiers:
            if m.type == "ARMATURE":
                m.object = skel
        ob.parent = skel
        ob.parent_type = "OBJECT"
        ob.matrix_world = mw
        ob.name = RENAME.get(n, n.replace("Fem-A_", "Tia_").replace(".001", ""))
        kept.append(ob)
    return kept

def cleanup(keep):
    keep_names = {o.name for o in keep}
    for ob in list(bpy.data.objects):
        if ob.name not in keep_names:
            bpy.data.objects.remove(ob, do_unlink=True)
    for a in list(bpy.data.actions):
        if a.name.startswith("src_"):
            bpy.data.actions.remove(a)
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

def export(skel, meshes):
    os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in [skel] + meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = skel
    want = dict(filepath=OUT_GLB, export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True, export_frame_step=1,
                export_anim_slide_to_zero=True, export_optimize_animation_size=True, export_reset_pose_bones=True,
                export_skins=True, export_all_influences=False, export_def_bones=False,
                export_morph=True, export_morph_normal=False, export_morph_tangent=False, export_morph_animation=False,
                export_image_format="AUTO", export_texcoords=True, export_normals=True, export_tangents=False,
                export_materials="EXPORT", export_cameras=False, export_lights=False, export_extras=False,
                export_bake_animation=False, export_anim_single_armature=True)
    props = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    kw = {k: v for k, v in want.items() if k in props}
    log["export_dropped_options"] = [k for k in want if k not in props]
    r = bpy.ops.export_scene.gltf(**kw)
    log["export_result"] = list(r)
    log["glb_bytes"] = os.path.getsize(OUT_GLB)

def run():
    bpy.ops.wm.open_mainfile(filepath=IN_BLEND)
    src = bpy.data.objects[SRC_RIG]
    for c in CLIPS:
        bpy.data.actions[c].name = "src_" + c
    bpy.context.scene.frame_set(0)
    skel, names, parent_of = build_skeleton(src)
    bake(src, skel, names, parent_of)
    meshes = rebind_meshes(skel, src)
    src.animation_data.action = None
    cleanup([skel] + meshes)
    # rest pose in viewport for the saved file
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND, compress=True)
    export(skel, meshes)
    tris = 0
    for o in meshes:
        tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
    log["meshes"] = len(meshes); log["tris"] = tris
    log["actions"] = [a.name for a in bpy.data.actions]
    return log

if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
