import bpy, json, sys, os, math
from mathutils import Vector
argv = sys.argv[sys.argv.index("--")+1:]
OUT, ACTION, FRAME, ENGINE = argv[0], argv[1], int(argv[2]), argv[3]
TIA_POS = [float(x) for x in argv[4].split(",")] if len(argv) > 4 else [0, 2.0, 0]
TIA_YAW = float(argv[5]) if len(argv) > 5 else 0.0
def run():
    bpy.ops.import_scene.gltf(filepath=r"V:\PICO\assets-src\tia\out\tia.glb")
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.location = TIA_POS; arm.rotation_euler = (0, 0, math.radians(TIA_YAW))
    arm.animation_data_create(); act = bpy.data.actions[ACTION]; arm.animation_data.action = act
    try:
        if arm.animation_data.action_slot is None: arm.animation_data.action_slot = act.slots[0]
    except Exception: pass
    sc = bpy.context.scene; sc.render.fps = 30; sc.frame_set(FRAME)
    cd = bpy.data.cameras.new("Eye"); cam = bpy.data.objects.new("Eye", cd); sc.collection.objects.link(cam); sc.camera = cam
    cd.lens = 18; cam.location = (0.0, -0.2, 1.62)
    cam.rotation_euler = (Vector((0, 2.2, 1.0)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.resolution_x = 960; sc.render.resolution_y = 720; sc.render.image_settings.file_format = "JPEG"
    if ENGINE == "EEVEE":
        sc.render.engine = "BLENDER_EEVEE"
        w = bpy.data.worlds.new("W"); sc.world = w; w.color = (0.35, 0.33, 0.30)
        for nm, typ, loc, en, col in (("LampL", "POINT", (-1.45, 2.35, 1.5), 120, (1, .8, .55)), ("Ceil", "AREA", (0, 0.8, 2.6), 300, (1, .95, .9)),
                                      ("Win", "AREA", (1.95, 2.9, 1.45), 150, (.8, .9, 1))):
            ld = bpy.data.lights.new(nm, typ); ld.energy = en; ld.color = col
            if typ == "AREA": ld.size = 2.0
            lo = bpy.data.objects.new(nm, ld); lo.location = loc; sc.collection.objects.link(lo)
            if nm == "Win": lo.rotation_euler = (math.radians(90), 0, 0)
        try: sc.eevee.taa_render_samples = 32
        except Exception: pass
    else:
        sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "TEXTURE"
    sc.render.filepath = OUT
    bpy.ops.render.render(write_still=True)
    return {"out": OUT, "engine": sc.render.engine}
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
