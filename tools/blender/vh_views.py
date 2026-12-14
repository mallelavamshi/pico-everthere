"""Workbench views of vh_raw.blend: zoomed plan of the living area + perspective shots.
Args: <outdir> <views.json>  views.json: [{"name","loc":[x,y,z],"look":[x,y,z],"lens":mm}]  (look = target point)"""
import bpy, json, os, sys
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]; OUT = argv[0]; VIEWS = json.load(open(argv[1]))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = os.environ.get("VH_COLOR", "RANDOM"); sh.show_cavity = True; sh.show_backface_culling = False
sc.render.image_settings.file_format = "JPEG"
for v in VIEWS:
    cd = bpy.data.cameras.new(v["name"])
    if v.get("ortho"):
        cd.type = "ORTHO"; cd.ortho_scale = v["ortho"]; cd.clip_start = v.get("clip_start", 0.1); cd.clip_end = 100
    else:
        cd.lens = v.get("lens", 16); cd.clip_start = 0.05
    co = bpy.data.objects.new(v["name"], cd); sc.collection.objects.link(co); co.location = v["loc"]
    d = Vector(v["look"]) - Vector(v["loc"])
    co.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    sc.camera = co; sc.render.resolution_x = v.get("w", 1280); sc.render.resolution_y = v.get("h", 800)
    sc.render.filepath = os.path.join(OUT, v["name"] + ".jpg"); bpy.ops.render.render(write_still=True)
print("@@JSON@@done")
