"""Identify Mixamo FBX clips: skeleton, frame range, root motion, hip heights, plus a 4-frame side-view strip each.
Run: blender -b --factory-startup --python-exit-code 1 -P mixamo_inspect.py -- <fbx_dir> <out_dir>
Prints one @@JSON@@ line with per-file measurements (metres, Blender world space: -Y is the character's front).
"""
import bpy, sys, os, json
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
SRC, OUT = args[0], args[1]
os.makedirs(OUT, exist_ok=True)
files = sorted(f for f in os.listdir(SRC) if f.lower().endswith(".fbx"))
sc = bpy.context.scene


def wipe():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.actions, bpy.data.materials,
                 bpy.data.images, bpy.data.cameras, bpy.data.curves, bpy.data.lights):
        for d in list(coll):
            coll.remove(d)


def stage():
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "SINGLE"
    sc.render.resolution_x, sc.render.resolution_y = 300, 340
    sc.render.image_settings.file_format = "PNG"
    bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
    cd = bpy.data.cameras.new("C"); cd.lens = 35
    cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam
    cu = bpy.data.curves.new("T", "FONT"); cu.size = 0.09
    txt = bpy.data.objects.new("T", cu); sc.collection.objects.link(txt)
    txt.parent = cam; txt.location = (-0.62, 0.62, -2.0)
    return cam, txt


res = {}
for fn in files:
    wipe()
    cam, txt = stage()
    bpy.ops.import_scene.fbx(filepath=os.path.join(SRC, fn))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    act = arm.animation_data.action if arm.animation_data else None
    pbs = {b.name: b for b in arm.pose.bones}
    hips = next(n for n in pbs if n.endswith("Hips"))
    pre = hips[:-4]
    f0, f1 = (int(round(v)) for v in act.frame_range)
    mw = arm.matrix_world

    def wpos(name):
        return mw @ pbs[pre + name].head

    def wrest(name):
        return mw @ arm.data.bones[pre + name].head_local

    track = []
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        bpy.context.view_layer.update()
        h = wpos("Hips"); fl = wpos("LeftToeBase"); fr = wpos("RightToeBase"); hd = wpos("Head")
        track.append((f, h.copy(), min(fl.z, fr.z), hd.copy()))
    hz = [t[1].z for t in track]
    info = dict(
        armature=arm.name, prefix=pre, bones=len(pbs), action=act.name, frames=[f0, f1], fps=sc.render.fps,
        obj_scale=[round(v, 4) for v in arm.scale], obj_rot_deg=[round(v * 57.2958, 1) for v in arm.rotation_euler],
        meshes=[o.name for o in bpy.data.objects if o.type == "MESH" and o.parent == arm],
        rest_hips_z=round(wrest("Hips").z, 3), rest_hipjoint_z=round(wrest("LeftUpLeg").z, 3),
        rest_head_z=round(wrest("Head").z, 3),
        hips_start=[round(v, 3) for v in track[0][1]], hips_end=[round(v, 3) for v in track[-1][1]],
        hips_z_min=round(min(hz), 3), hips_z_max=round(max(hz), 3),
        toe_z_min=round(min(t[2] for t in track), 3),
        head_start=[round(v, 3) for v in track[0][3]], head_end=[round(v, 3) for v in track[-1][3]],
    )
    res[fn] = info
    # 4-frame side strip (camera to the character's right, looking at the mean hip position)
    mid = sum((t[1] for t in track), Vector()) / len(track)
    look = Vector((mid.x, mid.y, 0.8))
    cam.location = look + Vector((3.4, -1.2, 0.35))
    cam.rotation_euler = (look - cam.location).to_track_quat("-Z", "Y").to_euler()
    stem = os.path.splitext(fn)[0].replace(" ", "_").replace("(", "").replace(")", "")
    for i, f in enumerate([f0, f0 + (f1 - f0) // 3, f0 + 2 * (f1 - f0) // 3, f1]):
        sc.frame_set(f)
        txt.data.body = f"{fn}  f{f}" if i == 0 else f"f{f}"
        sc.render.filepath = os.path.join(OUT, f"{stem}_{i}.png")
        bpy.ops.render.render(write_still=True)
    print("done", fn, flush=True)

print("@@JSON@@" + json.dumps(res))
