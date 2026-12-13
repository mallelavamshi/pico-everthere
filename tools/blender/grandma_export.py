"""Export grandma (built by grandma_build.py) as a game-ready GLB for the PICO app.

- Bakes her body shape, reloads the Meta visemes + ARKit face shapes, deletes helper geometry.
- Gives every face mesh the app's 21 shapes in the app's order (FaceShapes in LipSync.kt), then the
  8 ARKit eye-look shapes for gaze. Other meshes get no shape keys.
- Retargets clips from a source skeleton (today: the stand-in clips on Tia's game skeleton) by matching
  world-space rotation deltas, with the arms first aligned to the source's rest pose.
- Bakes the grey-hair tint into the hair texture (glTF cannot carry the shader node).

Run: blender -b --python-exit-code 1 -P grandma_export.py -- <grandma.blend> <source_clips.blend> <out.glb>
"""
import bpy, sys, os, json, math
import numpy as np
from mathutils import Matrix, Vector, Quaternion

args = sys.argv[sys.argv.index("--") + 1:]
IN_BLEND, SRC_BLEND, OUT_GLB = args[0], args[1], args[2]
WORK = r"V:/PICO/assets-src/grandma/work"
TEXDIR = r"V:/PICO/assets-src/grandma/tex"
os.makedirs(WORK, exist_ok=True); os.makedirs(TEXDIR, exist_ok=True); os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)

CLIPS = ["stand_idle", "walk", "sit_down", "sit_idle", "sit_talk", "stand_up"]
SRC_FPS = 30   # frame rate of the source clips (tia_stage3.blend)
# Seated, her retargeted hips sit 5 cm lower than the sofa needs (shorter legs than the source).
# In these clips the hips are lifted by up to SIT_LIFT (scaled by how far down she is) and the legs
# re-solved with two-bone IK so the feet stay planted.
SIT_CLIPS = {"sit_down", "sit_idle", "sit_talk", "stand_up"}
SIT_LIFT = float(os.environ.get("GM_SIT_LIFT", "0.06"))
# retargeted seated feet float ~4 cm (her shin/thigh ratio differs from the source): plant them
FOOT_DROP = float(os.environ.get("GM_FOOT_DROP", "0.04"))
# (app name, MPFB name) in the app's index order, then extras
FACE = [("eyeBlinkLeft", "eyeBlinkLeft"), ("eyeBlinkRight", "eyeBlinkRight"), ("jawOpen", "jawOpen"),
        ("mouthSmileLeft", "mouthSmileLeft"), ("mouthSmileRight", "mouthSmileRight"), ("browInnerUp", "browInnerUp"),
        ("vrc.v_sil", "viseme_sil"), ("vrc.v_pp", "viseme_PP"), ("vrc.v_ff", "viseme_FF"), ("vrc.v_th", "viseme_TH"),
        ("vrc.v_dd", "viseme_DD"), ("vrc.v_kk", "viseme_kk"), ("vrc.v_ch", "viseme_CH"), ("vrc.v_ss", "viseme_SS"),
        ("vrc.v_nn", "viseme_nn"), ("vrc.v_rr", "viseme_RR"), ("vrc.v_aa", "viseme_aa"), ("vrc.v_ee", "viseme_E"),
        ("vrc.v_ih", "viseme_I"), ("vrc.v_oh", "viseme_O"), ("vrc.v_ou", "viseme_U")]
EXTRA = ["eyeLookUpLeft", "eyeLookUpRight", "eyeLookDownLeft", "eyeLookDownRight",
         "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight"]
SHAPES = FACE + [(n, n) for n in EXTRA]
FACE_MESH_HINTS = ("body", "eyebrow", "eyelash", "teeth", "tongue", "high-poly")

# grandma (MPFB game_engine) bone -> source (Tia game skeleton) bone
MAP = {"pelvis": "root.x", "spine_01": "spine_01.x", "spine_02": "spine_03.x", "spine_03": "spine_05.x",
       "neck_01": "neck.x", "head": "head.x"}
for s in ("l", "r"):
    MAP.update({f"clavicle_{s}": f"shoulder.{s}", f"upperarm_{s}": f"c_arm_stretch.{s}", f"lowerarm_{s}": f"c_forearm_stretch.{s}",
                f"hand_{s}": f"hand.{s}", f"thigh_{s}": f"c_thigh_stretch.{s}", f"calf_{s}": f"c_leg_stretch.{s}",
                f"foot_{s}": f"foot.{s}", f"ball_{s}": f"toes_01.{s}",
                f"thumb_01_{s}": f"thumb1.{s}", f"thumb_02_{s}": f"c_thumb2.{s}", f"thumb_03_{s}": f"c_thumb3.{s}"})
    for fg in ("index", "middle", "ring", "pinky"):
        MAP.update({f"{fg}_01_{s}": f"{fg}1.{s}", f"{fg}_02_{s}": f"c_{fg}2.{s}", f"{fg}_03_{s}": f"c_{fg}3.{s}"})
ALIGN = {f"{b}_{s}" for b in ("upperarm", "lowerarm", "hand") for s in ("l", "r")}
SRC_HIP, TGT_HIP = "c_thigh_twist.l", "thigh_l"   # hip-joint heights set the translation scale

log = {}
bpy.ops.wm.open_mainfile(filepath=IN_BLEND)
from bl_ext.user_default.mpfb.services.targetservice import TargetService
from bl_ext.user_default.mpfb.services.faceservice import FaceService
from bl_ext.user_default.mpfb.services.exportservice import ExportService

rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
basemesh = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.endswith(".body"))
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"
    pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)
if rig.animation_data:
    rig.animation_data.action = None
bpy.context.view_layer.update()

# ---------------------------------------------------------------- body shape + face shapes
children = [o for o in bpy.data.objects if o.type == "MESH" and o is not basemesh]
for o in children:
    if o.data.shape_keys:
        o.shape_key_clear()
TargetService.bake_targets(basemesh)
FaceService.load_targets(basemesh, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=True)
FaceService.interpolate_targets(basemesh)
ExportService.bake_modifiers_remove_helpers(basemesh, bake_masks=True, bake_subdiv=False, remove_helpers=True, also_proxy=True)
for m in list(basemesh.modifiers):
    if m.type in ("MASK", "SUBSURF"):
        basemesh.modifiers.remove(m)

def rebuild_keys(ob):
    """Basis + SHAPES in order; missing shapes become zero-delta copies of the basis."""
    me = ob.data
    n = len(me.vertices)
    have = {}
    if me.shape_keys:
        kb = me.shape_keys.key_blocks
        ref = me.shape_keys.reference_key
        base = np.empty(n * 3, np.float32); ref.data.foreach_get("co", base)
        for app, src in SHAPES:
            if src in kb:
                a = np.empty(n * 3, np.float32); kb[src].data.foreach_get("co", a); have[app] = a
    else:
        base = np.empty(n * 3, np.float32); me.vertices.foreach_get("co", base)
    ob.shape_key_clear()
    me.vertices.foreach_set("co", base)
    ob.shape_key_add(name="Basis", from_mix=False)
    missing = []
    for app, _ in SHAPES:
        k = ob.shape_key_add(name=app, from_mix=False)
        if app in have:
            k.data.foreach_set("co", have[app])
        else:
            missing.append(app)
        k.value = 0.0
    me.update()
    return {"keys": len(SHAPES), "missing": missing,
            "max_delta_mm": round(float(max((np.abs(v - base).max() for v in have.values()), default=0.0)) * 1000, 1)}

meshes = [o for o in bpy.data.objects if o.type == "MESH"]
log["shape_keys"] = {}
for o in meshes:
    if any(h in o.name.lower() for h in FACE_MESH_HINTS):
        log["shape_keys"][o.name] = rebuild_keys(o)
    elif o.data.shape_keys:
        o.shape_key_clear()

# ---------------------------------------------------------------- grey hair: bake the tint into pixels
def srgb_to_lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
def lin_to_srgb(c):
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.clip(c, 0, None), 1 / 2.4) - 0.055)

for o in meshes:
    for slot in o.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            continue
        nt = m.node_tree
        for hs in [n for n in nt.nodes if n.type == "HUE_SAT"]:
            src_link = hs.inputs["Color"].links[0] if hs.inputs["Color"].links else None
            tex = src_link.from_node if src_link else None
            if not tex or tex.type != "TEX_IMAGE":
                continue
            sat = hs.inputs["Saturation"].default_value; val = hs.inputs["Value"].default_value
            img = tex.image
            w, h = img.size
            px = np.empty(w * h * 4, np.float32); img.pixels.foreach_get(px)
            px = px.reshape(-1, 4)
            rgb = srgb_to_lin(px[:, :3])
            V = rgb.max(axis=1, keepdims=True)
            Vp = np.minimum(V * val, 1.0)
            r = np.where(V > 1e-6, Vp / np.maximum(V, 1e-6), 0.0)
            new = np.clip(Vp - (V - rgb) * r * sat, 0, 1)
            px[:, :3] = lin_to_srgb(new)
            out = bpy.data.images.new(os.path.splitext(img.name)[0] + "_grey", w, h, alpha=True)
            out.pixels.foreach_set(px.ravel())
            out.filepath_raw = os.path.join(TEXDIR, out.name + ".png")
            out.file_format = "PNG"
            out.save()
            tex.image = out
            for l in list(hs.outputs["Color"].links):
                nt.links.new(tex.outputs["Color"], l.to_socket)
            nt.nodes.remove(hs)
            log.setdefault("baked_tints", []).append(out.filepath_raw)

# skin and clothes opaque; hair, brows and lashes cut-out (glTF MASK via a Round node, as Tia used)
for o in meshes:
    low = o.name.lower()
    # high-poly eyes: the cornea shell over the iris is see-through via texture alpha
    keep_alpha = any(h in low for h in ("eyebrow", "eyelash", "ponytail", "hair", "high-poly"))
    for slot in o.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            continue
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf:
            continue
        m.surface_render_method = "DITHERED"
        if not keep_alpha:
            for l in list(bsdf.inputs["Alpha"].links):
                nt.links.remove(l)
            bsdf.inputs["Alpha"].default_value = 1.0
            # skin and eyes are closed meshes: cull back faces (cheaper on the headset)
            m.use_backface_culling = any(h in low for h in ("body", "high-poly"))
        elif any(h in low for h in ("eyebrow", "eyelash")):
            m.use_backface_culling = False      # thin strands: keep soft alpha (glTF BLEND), a cut-out erases them
        elif bsdf.inputs["Alpha"].links:
            src_sock = bsdf.inputs["Alpha"].links[0].from_socket
            rnd = nt.nodes.new("ShaderNodeMath"); rnd.operation = "ROUND"
            nt.links.new(src_sock, rnd.inputs[0])
            nt.links.new(rnd.outputs[0], bsdf.inputs["Alpha"])
            m.use_backface_culling = False

# ---------------------------------------------------------------- retarget clips
with bpy.data.libraries.load(SRC_BLEND, link=False) as (src_lib, dst):
    dst.objects = [n for n in src_lib.objects if n == "Tia"]
    dst.actions = [n for n in src_lib.actions if n in CLIPS]
src = dst.objects[0]
bpy.context.scene.collection.objects.link(src)
src_acts = {a.name: a for a in dst.actions}
for a in src_acts.values():
    a.name = "src_" + a.name
sc = bpy.context.scene
sc.render.fps, sc.render.fps_base = SRC_FPS, 1.0   # keyframes are copied 1:1, so play at the source rate
log["fps"] = sc.render.fps

def preorder(arm):
    out = []
    def rec(b):
        out.append(b.name)
        for c in b.children:
            rec(c)
    for b in arm.bones:
        if b.parent is None:
            rec(b)
    return out

order = preorder(rig.data)
parent = {b.name: (b.parent.name if b.parent else None) for b in rig.data.bones}
T_rest = {n: rig.data.bones[n].matrix_local.copy() for n in order}
local_rest = {n: (T_rest[parent[n]].inverted() @ T_rest[n]) if parent[n] else T_rest[n] for n in order}
S_rest = {b.name: b.matrix_local.copy() for b in src.data.bones}
S_rest_rot_inv = {n: m.to_3x3().normalized().inverted() for n, m in S_rest.items()}

# target posed into the source's rest pose: inherit down the chain, aligning the arms to the source directions
T_ref = {}
for n in order:
    p = parent[n]
    inherited = (T_ref[p] @ local_rest[n].to_3x3().normalized()) if p else T_rest[n].to_3x3().normalized()
    if n in ALIGN:
        now = inherited @ Vector((0, 1, 0))
        want = S_rest[MAP[n]].to_3x3().normalized() @ Vector((0, 1, 0))
        inherited = now.rotation_difference(want).to_matrix() @ inherited
    T_ref[n] = inherited
k_hip = T_rest[TGT_HIP].translation.z / S_rest[SRC_HIP].translation.z
log["hip_scale"] = round(k_hip, 3)
src_root_rest = S_rest[MAP["pelvis"]].translation

rig.animation_data_create()
src.animation_data_create()
dg = bpy.context.evaluated_depsgraph_get()
made = {}

# source hip height when fully seated (start of sit_idle), to scale the lift
src.animation_data.action = src_acts["sit_idle"]
sc.frame_set(int(round(src_acts["sit_idle"].frame_range[0])))
src_sit_z = src.evaluated_get(dg).pose.bones[MAP["pelvis"]].matrix.translation.z
src_stand_z = src_root_rest.z
log["src_sit_root_z"] = round(src_sit_z, 3)

def leg_ik(W, s, foot0, ball0, drop=0.0):
    """Re-bend thigh/calf so the foot returns to its pre-lift world transform."""
    th, ca, ft, bl = f"thigh_{s}", f"calf_{s}", f"foot_{s}", f"ball_{s}"
    down = Matrix.Translation((0, 0, -drop))
    foot0 = down @ foot0; ball0 = down @ ball0
    hip = W[th].translation.copy(); knee = W[ca].translation.copy(); ank = W[ft].translation.copy()
    L1 = (knee - hip).length; L2 = (ank - knee).length
    tgt = foot0.translation
    v = tgt - hip
    d = min(v.length, L1 + L2 - 1e-4)
    u = v.normalized()
    pole = (knee - hip) - u * (knee - hip).dot(u)
    if pole.length < 1e-6:
        return
    pole.normalize()
    ca_ = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    new_knee = hip + u * (L1 * ca_) + pole * (L1 * math.sqrt(1 - ca_ * ca_))
    new_ank = hip + u * d
    R1 = (knee - hip).rotation_difference(new_knee - hip).to_matrix()
    R2 = (ank - knee).rotation_difference(new_ank - new_knee).to_matrix()
    W[th] = Matrix.Translation(hip) @ (R1 @ W[th].to_3x3().normalized()).to_4x4()
    W[ca] = Matrix.Translation(new_knee) @ (R2 @ W[ca].to_3x3().normalized()).to_4x4()
    off = new_ank - tgt
    W[ft] = Matrix.Translation(off) @ foot0
    W[bl] = Matrix.Translation(off) @ ball0
    # toes etc. (none on this rig below ball)
for clip in CLIPS:
    sa = src_acts.get(clip)
    if not sa:
        continue
    src.animation_data.action = sa
    f0, f1 = int(round(sa.frame_range[0])), int(round(sa.frame_range[1]))
    frames = list(range(f0, f1 + 1))
    rot = {n: [] for n in order}
    pel_loc = []
    for f in frames:
        sc.frame_set(f)
        se = src.evaluated_get(dg)
        P = {n: se.pose.bones[n].matrix.copy() for n in set(MAP.values())}
        W = {}
        for n in order:
            p = parent[n]
            if n == "pelvis":
                pos = T_rest[n].translation + (P[MAP[n]].translation - src_root_rest) * k_hip
            elif p:
                pos = (W[p] @ local_rest[n]).translation
            else:
                pos = T_rest[n].translation
            if n in MAP:
                s = MAP[n]
                R = (P[s].to_3x3().normalized() @ S_rest_rot_inv[s]) @ T_ref[n]
            elif p:
                R = W[p].to_3x3().normalized() @ local_rest[n].to_3x3().normalized()
            else:
                R = T_rest[n].to_3x3().normalized()
            W[n] = Matrix.Translation(pos) @ R.to_4x4()
        if clip in SIT_CLIPS and SIT_LIFT > 0:
            k = (src_stand_z - P[MAP["pelvis"]].translation.z) / max(src_stand_z - src_sit_z, 1e-3)
            k = max(0.0, min(1.0, k))
            if k > 0:
                feet = {s: (W[f"foot_{s}"].copy(), W[f"ball_{s}"].copy()) for s in ("l", "r")}
                lift = Matrix.Translation((0, 0, SIT_LIFT * k))
                for n in order:
                    if n != "Root":
                        W[n] = lift @ W[n]
                for s in ("l", "r"):
                    leg_ik(W, s, *feet[s], drop=FOOT_DROP * k)
        for n in order:
            p = parent[n]
            local_pose = (W[p].inverted() @ W[n]) if p else W[n]
            basis = local_rest[n].inverted() @ local_pose
            l, q, _ = basis.decompose()
            prev = rot[n][-1] if rot[n] else None
            if prev is not None and prev.dot(q) < 0:
                q = -q
            rot[n].append(q)
            if n == "pelvis":
                pel_loc.append(l)
    act = bpy.data.actions.new(clip)
    act.use_fake_user = True
    rig.animation_data.action = act
    for n in order:
        chans = [("rotation_quaternion", rot[n], 4)]
        if n == "pelvis":
            chans.append(("location", pel_loc, 3))
        for path, vals, size in chans:
            for i in range(size):
                fc = act.fcurve_ensure_for_datablock(rig, f'pose.bones["{n}"].{path}', index=i, group_name=n)
                fc.keyframe_points.add(len(frames))
                co = []
                for fi, v in zip(frames, vals):
                    co += [float(fi - f0), float(v[i])]
                fc.keyframe_points.foreach_set("co", co)
                fc.update()
    made[clip] = len(frames)
    rig.animation_data.action = None
log["clips"] = made

# measurements the app needs: seated pelvis and head heights (rig at origin)
rig.animation_data.action = bpy.data.actions["sit_idle"]
sc.frame_set(int(bpy.data.actions["sit_idle"].frame_range[0]) + 10)
bpy.context.view_layer.update()
re = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
log["sit_idle_pelvis_z"] = round(re.pose.bones["pelvis"].head.z, 3)
log["sit_idle_head"] = [round(v, 3) for v in re.pose.bones["head"].head]
rig.animation_data.action = bpy.data.actions["stand_idle"]
sc.frame_set(0)

# drop the source skeleton and its actions
src_arm = src.data
bpy.data.objects.remove(src, do_unlink=True)
bpy.data.armatures.remove(src_arm)
for a in list(src_acts.values()):
    bpy.data.actions.remove(a)

# ---------------------------------------------------------------- names + export
rig.name = rig.data.name = "Grandma"
for o in meshes:
    o.name = "Grandma_" + o.name.split(".", 1)[-1].replace("-", "_")
for o in list(bpy.data.objects):
    if o.type in ("LIGHT", "CAMERA"):
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(WORK, "grandma_export.blend"))

for o in bpy.context.view_layer.objects:
    o.select_set(False)
export_objs = [rig] + [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig]
for o in export_objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = rig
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
log["export_result"] = list(bpy.ops.export_scene.gltf(**kw))
log["glb_bytes"] = os.path.getsize(OUT_GLB)
log["meshes"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in export_objs if o.type == "MESH"}
log["tris"] = sum(log["meshes"].values())
print("@@JSON@@" + json.dumps(log, default=str))
