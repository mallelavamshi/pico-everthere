"""Import an avatar GLB in a clean scene, verify face shape order against the app's list, render face tests.
Run: blender -b --factory-startup --python-exit-code 1 -P glb_face_check.py -- <in.glb> <outdir>
"""
import bpy, sys, os, json
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
GLB, OUT = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
APP = ["eyeBlinkLeft", "eyeBlinkRight", "jawOpen", "mouthSmileLeft", "mouthSmileRight", "browInnerUp",
       "vrc.v_sil", "vrc.v_pp", "vrc.v_ff", "vrc.v_th", "vrc.v_dd", "vrc.v_kk", "vrc.v_ch",
       "vrc.v_ss", "vrc.v_nn", "vrc.v_rr", "vrc.v_aa", "vrc.v_ee", "vrc.v_ih", "vrc.v_oh", "vrc.v_ou"]
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=GLB)
log = {"order_ok": {}, "actions": {a.name: list(a.frame_range) for a in bpy.data.actions}}
faces = []
for o in bpy.data.objects:
    if o.type == "MESH" and o.data.shape_keys:
        names = [k.name for k in o.data.shape_keys.key_blocks][1:]
        log["order_ok"][o.name] = names[:len(APP)] == APP
        faces.append(o)
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
if rig.animation_data:
    rig.animation_data.action = None
for pb in rig.pose.bones:
    pb.matrix_basis.identity()
bpy.context.view_layer.update()
head = rig.matrix_world @ rig.pose.bones["head"].head
log["head_world"] = [round(v, 3) for v in head]

sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"; sc.eevee.taa_render_samples = 16
sc.render.resolution_x = sc.render.resolution_y = 420
sc.render.image_settings.file_format = "JPEG"
sc.view_settings.view_transform = "AgX"
w = bpy.data.worlds.new("W"); sc.world = w
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.6, 0.6, 0.62, 1); bg.inputs["Strength"].default_value = 1.2
ld = bpy.data.lights.new("K", "AREA"); ld.energy = 60; ld.size = 1.0
lo = bpy.data.objects.new("K", ld); sc.collection.objects.link(lo)
lo.location = head + Vector((0.5, -0.9, 0.4)); lo.rotation_euler = (head - lo.location).to_track_quat("-Z", "Y").to_euler()
cd = bpy.data.cameras.new("C"); cd.lens = 85
cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam
target = head + Vector((0, -0.02, 0.07))
cam.location = target + Vector((0, -0.75, 0.02))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
tests = {"neutral": {}, "aa_jaw": {"vrc.v_aa": 1.0, "jawOpen": 0.3}, "blink": {"eyeBlinkLeft": 1, "eyeBlinkRight": 1},
         "smile": {"mouthSmileLeft": 0.7, "mouthSmileRight": 0.7}, "oh": {"vrc.v_oh": 1.0}, "look_left": {"eyeLookOutLeft": 1, "eyeLookInRight": 1}}
for tag, ws in tests.items():
    for o in faces:
        for k in o.data.shape_keys.key_blocks[1:]:
            k.value = ws.get(k.name, 0.0)
    sc.render.filepath = os.path.join(OUT, f"glb_{tag}.jpg")
    bpy.ops.render.render(write_still=True)
print("@@JSON@@" + json.dumps(log))
