"""Close front-3/4 views of chosen Mixamo clip frames, plus per-frame hip yaw for the given clips.
Run: blender -b --factory-startup --python-exit-code 1 -P mixamo_views.py -- <fbx_dir> <out_dir> "<file>:<f>,<f>;<file>:<f>"
"""
import bpy, sys, os, json, math
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT, SPEC = args[0], args[1], args[2]
os.makedirs(OUT, exist_ok=True)
sc = bpy.context.scene
res = {}
for item in SPEC.split(";"):
    fn, frames = item.split(":")
    frames = [int(f) for f in frames.split(",")]
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.actions, bpy.data.cameras, bpy.data.curves):
        for d in list(coll):
            coll.remove(d)
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.render.resolution_x, sc.render.resolution_y = 420, 520
    sc.render.image_settings.file_format = "PNG"
    bpy.ops.mesh.primitive_plane_add(size=8)
    cd = bpy.data.cameras.new("C"); cd.lens = 45
    cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam
    cu = bpy.data.curves.new("T", "FONT"); cu.size = 0.07
    txt = bpy.data.objects.new("T", cu); sc.collection.objects.link(txt); txt.parent = cam; txt.location = (-0.42, 0.52, -2.0)
    bpy.ops.import_scene.fbx(filepath=os.path.join(SRC, fn))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pre = next(b.name for b in arm.pose.bones if b.name.endswith("Hips"))[:-4]
    act = arm.animation_data.action
    f0, f1 = (int(round(v)) for v in act.frame_range)
    yaw = []
    for f in range(f0, f1 + 1, 3):
        sc.frame_set(f)
        m = arm.matrix_world @ arm.pose.bones[pre + "Hips"].matrix
        l = m @ arm.pose.bones[pre + "LeftUpLeg"].bone.head_local * 0  # unused
        # facing = direction of the hips' local +Z (Mixamo hips face forward along +Z)
        fwd = (m.to_3x3().normalized() @ Vector((0, 0, 1)))
        yaw.append((f, round(math.degrees(math.atan2(fwd.x, -fwd.y)), 0)))
    res[fn] = yaw
    stem = os.path.splitext(fn)[0].replace(" ", "_").replace("(", "").replace(")", "")
    for f in frames:
        sc.frame_set(f)
        h = arm.matrix_world @ arm.pose.bones[pre + "Hips"].head
        look = Vector((h.x, h.y, 0.75))
        cam.location = look + Vector((0.9, -2.6, 0.75))
        cam.rotation_euler = (look - cam.location).to_track_quat("-Z", "Y").to_euler()
        txt.data.body = f"{fn} f{f}"
        sc.render.filepath = os.path.join(OUT, f"{stem}_f{f}.png")
        bpy.ops.render.render(write_still=True)
print("@@JSON@@" + json.dumps(res))
