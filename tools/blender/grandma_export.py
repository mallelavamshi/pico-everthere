"""Export grandma (built by grandma_build.py) as a game-ready GLB for the PICO app.

- Bakes her body shape, reloads the Meta visemes + ARKit face shapes, deletes helper geometry.
- Gives every face mesh the app's 21 shapes in the app's order (FaceShapes in LipSync.kt), then the
  8 ARKit eye-look shapes for gaze. Other meshes get no shape keys.
- Adds her clips, retargeted from Mixamo FBX files (avatar_clips.py; grandma_reclip.py redoes only them).
- Bakes the grey-hair tint into the hair texture (glTF cannot carry the shader node).

Run: blender -b --python-exit-code 1 -P grandma_export.py -- <grandma.blend> <mixamo_dir> <out.glb>
"""
import bpy, sys, os, json
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avatar_clips

args = sys.argv[sys.argv.index("--") + 1:]
IN_BLEND, MIXAMO_DIR, OUT_GLB = args[0], args[1], args[2]
WORK = r"V:/PICO/assets-src/grandma/work"
TEXDIR = r"V:/PICO/assets-src/grandma/tex"
os.makedirs(WORK, exist_ok=True); os.makedirs(TEXDIR, exist_ok=True); os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)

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

# ---------------------------------------------------------------- clips
avatar_clips.build(rig, MIXAMO_DIR, log)

# ---------------------------------------------------------------- names + export
rig.name = rig.data.name = "Grandma"
for o in meshes:
    o.name = "Grandma_" + o.name.split(".", 1)[-1].replace("-", "_")
for o in list(bpy.data.objects):
    if o.type in ("LIGHT", "CAMERA"):
        bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(WORK, "grandma_export.blend"))

avatar_clips.export_glb(rig, OUT_GLB, log)
print("@@JSON@@" + json.dumps(log, default=str))
