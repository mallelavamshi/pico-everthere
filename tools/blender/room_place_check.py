"""Place the exported avatar in the exported room exactly as the app does, and render chosen clip frames.

The app loads the room at the origin and puts the avatar's root at the walk's stop point (stage x, z;
yaw 0 = facing the viewer). glTF import maps stage (x, y, z) to Blender (x, -z, y).
Run: blender -b --factory-startup --python-exit-code 1 -P room_place_check.py -- <room.glb> <avatar.glb> <stop_x> <stop_z> <outdir> "clip:frame,..."
"""
import bpy, sys, os, json
from mathutils import Vector

a = sys.argv[sys.argv.index("--") + 1:]
ROOM, AVATAR, SX, SZ, OUT, SHOTS = a[0], a[1], float(a[2]), float(a[3]), a[4], a[5]
os.makedirs(OUT, exist_ok=True)
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=ROOM)
before = set(bpy.data.objects)
before_act = set(bpy.data.actions)
bpy.ops.import_scene.gltf(filepath=AVATAR)
new = [o for o in bpy.data.objects if o not in before]
arm = next(o for o in new if o.type == "ARMATURE")
for o in new:
    if o.parent is None:
        o.location = (SX, -SZ, 0.0)
acts = {a.name: a for a in bpy.data.actions if a not in before_act}

sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"
sc.display.shading.light = "STUDIO"
sc.display.shading.color_type = "TEXTURE"
sc.display.shading.show_shadows = True
sc.render.resolution_x, sc.render.resolution_y = 640, 480
sc.render.image_settings.file_format = "JPEG"
cd = bpy.data.cameras.new("C"); cd.lens = 28
cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam


def shoot(tag, loc, look):
    cam.location = loc
    cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = os.path.join(OUT, tag + ".jpg")
    bpy.ops.render.render(write_still=True)


res = {}
arm.animation_data_create()
for item in SHOTS.split(","):
    clip, f = item.split(":")
    act = next(v for k, v in acts.items() if k == clip or k.startswith(clip))
    arm.animation_data.action = act
    if hasattr(arm.animation_data, "action_slot") and act.slots:
        arm.animation_data.action_slot = act.slots[0]
    f0 = int(act.frame_range[0])
    sc.frame_set(f0 + int(f))
    bpy.context.view_layer.update()
    pel = arm.matrix_world @ arm.pose.bones["pelvis"].head
    res[f"{clip}:{f}"] = [round(v, 3) for v in pel]
    tgt = (SX, -SZ + 0.25, 0.75)
    shoot(f"{clip}_{f}_viewer", (0.0, 0.0, 1.55), tgt)        # standing viewer at the stage origin
    shoot(f"{clip}_{f}_side", (SX + 2.4, -SZ + 0.25, 0.95), tgt)
print("@@JSON@@" + json.dumps({"actions": list(acts), "pelvis_world": res}))
