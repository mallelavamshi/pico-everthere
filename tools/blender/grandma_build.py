"""Build a grandma with MPFB (MakeHuman for Blender) from a JSON variant, add the game-engine skeleton and
Meta visemes + ARKit face shapes, render preview shots, and save a .blend.

Run (needs the MPFB extension enabled in the Blender profile, so no --factory-startup):
  blender -b --python-exit-code 1 -P grandma_build.py -- <variant.json> <outdir>

variant.json keys: name, phenotype{gender,age,muscle,weight,height,proportions,cupsize,firmness,race{asian,caucasian,african}},
  skin (MPFB skin name, or absolute path to an .mhmat), hair, eyebrows, eyelashes, eye_color, clothes[list], grey_hair (bool)
"""
import bpy, sys, os, json, math
from mathutils import Vector, Matrix

args = sys.argv[sys.argv.index("--") + 1:]
cfg = json.load(open(args[0], encoding="utf-8"))
outdir = args[1]
os.makedirs(outdir, exist_ok=True)
name = cfg["name"]

from bl_ext.user_default.mpfb.services.humanservice import HumanService
from bl_ext.user_default.mpfb.services.faceservice import FaceService
from bl_ext.user_default.mpfb.services.objectservice import ObjectService

# ---- empty scene
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)

EYES_UUID = "2c12f43b-1303-432c-b7ce-d78346baf2e6"   # high-poly eyes
skin = cfg["skin"]
skin_is_path = os.path.isabs(skin)
human_info = {
    "name": name,
    "phenotype": cfg["phenotype"],
    "rig": "game_engine",
    "eyes": "high-poly.mhclo",
    "eyebrows": cfg["eyebrows"] + ".mhclo",
    "eyelashes": cfg["eyelashes"] + ".mhclo",
    "teeth": "teeth_base.mhclo",
    "tongue": "tongue01.mhclo",
    "hair": cfg["hair"] + ".mhclo",
    "proxy": "",
    "targets": [],
    "clothes": [c + ".mhclo" for c in cfg["clothes"]],
    "skin_mhmat": "" if skin_is_path else skin + ".mhmat",
    "skin_material_type": "GAMEENGINE",
    "eyes_material_type": "GAMEENGINE",
    "clothes_material_type": "GAMEENGINE",
    "skin_material_settings": {},
    "eyes_material_settings": {},
    "alternative_materials": {EYES_UUID: cfg.get("eye_color", "brown") + ".mhmat"},
    "expressions": [],
}
settings = HumanService.get_default_deserialization_settings()
settings.update({"subdiv_levels": 0, "override_skin_model": "GAMEENGINE", "override_clothes_model": "GAMEENGINE",
                 "override_eyes_model": "GAMEENGINE", "override_rig": "PRESET"})
basemesh = HumanService.deserialize_from_dict(human_info, settings)
if skin_is_path:
    HumanService.set_character_skin(skin, basemesh, skin_type="GAMEENGINE", material_instances=False)

# ---- face shapes: Meta visemes (the app's lip-sync set) + ARKit face units, copied onto eyebrows/lashes/teeth/tongue
FaceService.load_targets(basemesh, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=True)
FaceService.interpolate_targets(basemesh)

rig = basemesh.parent
children = [o for o in bpy.data.objects if o.type == "MESH"]

# ---- grey hair (tint the diffuse feeding Base Color)
def tint(ob, sat=0.12, val=2.4):
    for slot in ob.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            continue
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf or not bsdf.inputs["Base Color"].links:
            continue
        link = bsdf.inputs["Base Color"].links[0]
        src = link.from_socket
        hs = nt.nodes.new("ShaderNodeHueSaturation")
        hs.inputs["Saturation"].default_value = sat
        hs.inputs["Value"].default_value = val
        nt.links.remove(link)
        nt.links.new(src, hs.inputs["Color"])
        nt.links.new(hs.outputs["Color"], bsdf.inputs["Base Color"])

hair_ob = next((o for o in children if "hair" in o.name.lower() or cfg["hair"] in o.name.lower()), None)
if cfg.get("grey_hair") and hair_ob:
    tint(hair_ob, 0.12, cfg.get("grey_value", 2.4))
if cfg.get("skin_tint"):
    tint(basemesh, *cfg["skin_tint"])

# ---- report
def tris(ob):
    me = ob.data
    me.calc_loop_triangles()
    return len(me.loop_triangles)

dg = bpy.context.evaluated_depsgraph_get()
def eval_tris(ob):
    ev = ob.evaluated_get(dg)
    m = ev.to_mesh(); m.calc_loop_triangles(); n = len(m.loop_triangles); ev.to_mesh_clear()
    return n

sk_names = [k.name for k in basemesh.data.shape_keys.key_blocks] if basemesh.data.shape_keys else []
report = {
    "name": name,
    "objects": {o.name: {"tris": tris(o), "eval_tris": eval_tris(o), "mats": [s.material.name if s.material else None for s in o.material_slots],
                         "shape_keys": len(o.data.shape_keys.key_blocks) if o.data.shape_keys else 0} for o in children},
    "rig": rig.name if rig else None,
    "bones": [b.name for b in rig.data.bones] if rig else [],
    "basemesh_shape_keys": sk_names,
    "height_m": round(max((basemesh.matrix_world @ Vector(c))[2] for c in basemesh.bound_box), 3),
}

# ---- facing: eyes in front of the head bone tells us which way she looks
eyes_ob = ObjectService.find_object_of_type_amongst_nearest_relatives(basemesh, "Eyes")
_ev = eyes_ob.evaluated_get(dg).to_mesh()
eye_c = sum((eyes_ob.matrix_world @ v.co for v in _ev.vertices), Vector()) / len(_ev.vertices)
eyes_ob.evaluated_get(dg).to_mesh_clear()
head_b = next((b for b in rig.data.bones if b.name.lower() == "head"), None) if rig else None
head_c = rig.matrix_world @ head_b.head_local if head_b else Vector((0, 0, eye_c.z - 0.08))
facing = -1.0 if eye_c.y < head_c.y else 1.0   # -1: faces -Y
report["facing_y"] = facing
report["eye_center"] = [round(v, 3) for v in eye_c]

# ---- relax the arms (rest pose is an A/T-pose): rotate upper arms down about the front axis
def lower_arms(deg):
    """Swing each upper arm (about the front axis) until it points `deg` below horizontal."""
    if not rig:
        return
    for n in ("upperarm_l", "upperarm_r"):
        b = rig.pose.bones.get(n)
        if not b:
            continue
        d = (b.tail - b.head).normalized()
        sx = 1.0 if d.x > 0 else -1.0
        t = Vector((sx * math.cos(math.radians(deg)), d.y, -math.sin(math.radians(deg)))).normalized()
        q = d.rotation_difference(t)
        head = b.head.copy()
        b.matrix = Matrix.Translation(head) @ q.to_matrix().to_4x4() @ Matrix.Translation(-head) @ b.matrix
        bpy.context.view_layer.update()
    report["arm_rest_deg"] = round(math.degrees(math.atan2(-(rig.data.bones["upperarm_l"].tail_local - rig.data.bones["upperarm_l"].head_local).z,
                                                          abs((rig.data.bones["upperarm_l"].tail_local - rig.data.bones["upperarm_l"].head_local).x))), 1)

# ---- render setup
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.eevee.taa_render_samples = 32
sc.render.resolution_x = sc.render.resolution_y = 800
sc.render.image_settings.file_format = "JPEG"
sc.render.image_settings.quality = 90
sc.view_settings.view_transform = "AgX"
world = bpy.data.worlds.new("PV_World"); sc.world = world
wn, wl = world.node_tree.nodes, world.node_tree.links
bg = next(n for n in wn if n.type == "BACKGROUND")
env = wn.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(r"C:/Program Files/Blender Foundation/Blender 5.2/5.2/datafiles/studiolights/world/interior.exr")
wl.new(env.outputs["Color"], bg.inputs["Color"]); bg.inputs["Strength"].default_value = 0.8

F = facing  # front direction along Y
def add_light(nm, loc, energy, size, color):
    ld = bpy.data.lights.new(nm, "AREA"); ld.energy = energy; ld.size = size; ld.color = color
    lo = bpy.data.objects.new(nm, ld); sc.collection.objects.link(lo); lo.location = loc
    lo.rotation_euler = (Vector((0, 0, 1.4)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
add_light("Key", (-1.2, 2.0 * F, 2.2), 260, 1.5, (1.0, 0.95, 0.88))
add_light("Fill", (1.6, 1.6 * F, 1.4), 90, 2.0, (0.9, 0.95, 1.0))
add_light("Rim", (0.8, -1.8 * F, 2.0), 160, 1.0, (1, 1, 1))
cd = bpy.data.cameras.new("PV_Cam"); cam = bpy.data.objects.new("PV_Cam", cd); sc.collection.objects.link(cam); sc.camera = cam

def shoot(tag, loc, look, lens):
    cam.location = loc
    cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    cd.lens = lens; cd.clip_start = 0.01
    bpy.context.view_layer.update()
    sc.render.filepath = os.path.join(outdir, f"{name}_{tag}.jpg")
    bpy.ops.render.render(write_still=True)
    print("shot", tag, flush=True)

def set_shapes(values):
    for o in children:
        if o.data.shape_keys:
            for kb in o.data.shape_keys.key_blocks:
                key = kb.name
                for want, v in values.items():
                    if key == want or key.endswith(want):
                        kb.value = v
    bpy.context.view_layer.update()

def clear_face():
    for o in children:
        if o.data.shape_keys:
            for kb in o.data.shape_keys.key_blocks:
                low = kb.name
                if "viseme" in low or any(t in low for t in ("mouth", "eye", "brow", "jaw", "cheek", "nose", "tongue")):
                    kb.value = 0.0

lower_arms(72)
H = report["height_m"]
E = eye_c
shoot("body", (0.0, 4.4 * F, H * 0.52), (0, 0, H * 0.5), 50)
shoot("face", (0.0, E.y + 0.72 * F, E.z), (E.x, E.y, E.z - 0.03), 85)
shoot("face34", (-0.45, E.y + 0.58 * F, E.z + 0.02), (E.x, E.y, E.z - 0.03), 85)
for tag, vals in [("smile", {"mouthSmileLeft": 0.75, "mouthSmileRight": 0.75, "cheekSquintLeft": 0.35, "cheekSquintRight": 0.35}),
                  ("aa", {"viseme_aa": 1.0}),
                  ("blink", {"eyeBlinkLeft": 1.0, "eyeBlinkRight": 1.0})]:
    clear_face(); set_shapes(vals)
    shoot(tag, (0.0, E.y + 0.72 * F, E.z), (E.x, E.y, E.z - 0.03), 85)
clear_face()

blend_dir = os.path.join(os.path.dirname(outdir.rstrip("/\\")), "..", "assets-src", "grandma")
blend_dir = os.path.normpath(r"V:/PICO/assets-src/grandma")
os.makedirs(blend_dir, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(blend_dir, name + ".blend"))
json.dump(report, open(os.path.join(outdir, name + "_report.json"), "w"), indent=1)
print("@@JSON@@", json.dumps({k: report.get(k) for k in ("name", "rig", "height_m", "facing_y", "eye_center", "arm_rest_deg")} |
                              {"bones": len(report["bones"]), "sk": len(sk_names),
                               "tris_total": sum(v["eval_tris"] for v in report["objects"].values())}))
