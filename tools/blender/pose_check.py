"""Render front and side views of an armature's clips at chosen frames (for checking retargeted motion).
Run: blender -b <file.blend> --python-exit-code 1 -P pose_check.py -- <outdir> <clip:frame,clip:frame,...>
"""
import bpy, sys, os
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
outdir = args[0]; os.makedirs(outdir, exist_ok=True)
shots = [(s.split(":")[0], int(s.split(":")[1])) for s in args[1].split(",")]
sc = bpy.context.scene
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
sc.render.engine = "BLENDER_EEVEE"
sc.eevee.taa_render_samples = 16
sc.render.resolution_x = sc.render.resolution_y = 520
sc.render.image_settings.file_format = "JPEG"
sc.view_settings.view_transform = "AgX"
w = bpy.data.worlds.new("W"); sc.world = w
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.55, 0.55, 0.58, 1); bg.inputs["Strength"].default_value = 1.0
ld = bpy.data.lights.new("Sun", "SUN"); ld.energy = 3.0
lo = bpy.data.objects.new("Sun", ld); sc.collection.objects.link(lo); lo.rotation_euler = (0.9, 0.2, -0.6)
# floor and a 0.40 m seat block for the sitting clips
bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0.33, 0.20)); seat = bpy.context.object
seat.scale = (0.9, 0.55, 0.40); seat.name = "Seat40"
cd = bpy.data.cameras.new("C"); cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam
cd.lens = 40
def shoot(tag, loc, look):
    cam.location = loc
    cam.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = os.path.join(outdir, tag + ".jpg")
    bpy.ops.render.render(write_still=True)
for clip, f in shots:
    act = bpy.data.actions[clip]
    rig.animation_data.action = act
    seat.hide_render = not clip.startswith("sit")
    sc.frame_set(int(act.frame_range[0]) + f)
    shoot(f"{clip}_{f}_front", (0.0, -3.2, 1.0), (0, 0, 0.75))
    shoot(f"{clip}_{f}_side", (3.2, 0.0, 1.0), (0, 0, 0.75))
    print("shot", clip, f, flush=True)
