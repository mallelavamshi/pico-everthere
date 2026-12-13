import bpy, json, sys, os
from mathutils import Vector
argv = sys.argv[sys.argv.index("--")+1:]
GLB, OUT, SPEC = argv[0], argv[1], argv[2]
def look_at(cam, t):
    cam.rotation_euler = (Vector(t) - cam.location).to_track_quat('-Z', 'Y').to_euler()
def box(name, x0, x1, y0, y1, z0, z1, col):
    me = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    f = [(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]
    me.from_pydata(v, [], f); ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    m = bpy.data.materials.new(name); m.diffuse_color = col; me.materials.append(m)
def run():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    bpy.ops.import_scene.gltf(filepath=GLB)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    acts = {a.name: a for a in bpy.data.actions}
    box("seat", -1.0, 1.0, 0.06, 0.62, 0.0, 0.45, (0.25, 0.32, 0.45, 1)); box("back", -1.0, 1.0, 0.48, 0.70, 0.45, 0.88, (0.22, 0.28, 0.40, 1))
    sc = bpy.context.scene; sc.render.fps = 30
    cd = bpy.data.cameras.new("C"); cam = bpy.data.objects.new("C", cd); sc.collection.objects.link(cam); sc.camera = cam; cd.lens = 40
    sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x = 400; sc.render.resolution_y = 500; sc.render.image_settings.file_format = "JPEG"
    arm.animation_data_create()
    done = []
    for item in SPEC.split(","):
        a, f = item.split(":")
        act = next((v for k, v in acts.items() if k == a or k.startswith(a + "_") or k.startswith(a)), None)
        if act is None: done.append((item, "missing")); continue
        arm.animation_data.action = act
        try:
            if arm.animation_data.action_slot is None and len(act.slots): arm.animation_data.action_slot = act.slots[0]
        except Exception: pass
        sc.frame_set(int(f))
        for view, loc in (("front", (0.9, -3.4, 1.1)), ("side", (3.4, -0.4, 1.0))):
            cam.location = loc; look_at(cam, (0, 0, 0.75))
            sc.render.filepath = os.path.join(OUT, f"rt_{a}_{int(f):03d}_{view}.jpg"); bpy.ops.render.render(write_still=True)
        done.append((item, act.name))
    return {"actions": list(acts), "done": done, "arm": arm.name, "dims": list(arm.dimensions)}
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
