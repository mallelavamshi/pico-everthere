"""Render workbench previews of rig clips at given frames, with a proxy couch.
args: out_dir  "action:frame,action:frame,..."  [rig_name]"""
import bpy, json, sys, os, math
from mathutils import Vector
argv = sys.argv[sys.argv.index("--")+1:]
OUT, SPEC = argv[0], argv[1]
RIGN = argv[2] if len(argv) > 2 else "Fem-A_Tia_RIG"
def look_at(cam, target):
    d = Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
def box(name, x0, x1, y0, y1, z0, z1, col):
    me = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]
    me.from_pydata(v, [], f); ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    m = bpy.data.materials.new(name); m.diffuse_color = col; me.materials.append(m)
    return ob
def run():
    sc = bpy.context.scene
    rig = bpy.data.objects[RIGN]
    box("seat", -1.0, 1.0, 0.06, 0.62, 0.0, 0.45, (0.25, 0.32, 0.45, 1))
    box("back", -1.0, 1.0, 0.48, 0.70, 0.45, 0.88, (0.22, 0.28, 0.40, 1))
    box("floor", -2, 2, -2, 2, -0.01, 0.0, (0.5, 0.45, 0.4, 1))
    cd = bpy.data.cameras.new("C"); cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam
    cd.lens = 40
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x = 400; sc.render.resolution_y = 500
    done = []
    for item in SPEC.split(","):
        a, f = item.split(":"); f = int(f)
        act = bpy.data.actions.get(a)
        rig.animation_data.action = act
        sc.frame_set(f)
        for view, loc in (("front", (0.9, -3.4, 1.1)), ("side", (3.4, -0.4, 1.0))):
            cam.location = loc; look_at(cam, (0, 0, 0.75))
            sc.render.filepath = os.path.join(OUT, f"{a}_{f:03d}_{view}.jpg")
            sc.render.image_settings.file_format = "JPEG"
            bpy.ops.render.render(write_still=True)
        done.append(item)
    return {"done": done}
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
