import bpy, json, sys, math, os
from mathutils import Vector
argv = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
OUT = argv[0]
ACTS = argv[1].split(",")
def look_at(cam, target):
    d = Vector(target) - cam.location
    cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
def run():
    sc = bpy.context.scene
    rig = bpy.data.objects["Fem-A_Tia_RIG"]
    info = {}
    pb = rig.pose.bones
    for n in ["c_foot_ik.l", "c_hand_ik.l", "c_arm_fk.l", "c_root_master.x", "c_root.x", "c_traj", "c_pos", "c_head.x", "c_neck.x", "c_spine_01.x", "c_leg_fk.l", "c_thigh_fk.l"]:
        if n in pb:
            info[n] = {k: (pb[n][k] if not hasattr(pb[n][k], "to_list") else pb[n][k].to_list()) for k in pb[n].keys() if not k.startswith("_")}
        else:
            info[n] = "MISSING"
    cam_data = bpy.data.cameras.new("PrevCam"); cam = bpy.data.objects.new("PrevCam", cam_data); sc.collection.objects.link(cam)
    cam_data.lens = 50
    sc.camera = cam
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "MATERIAL"
    sc.render.resolution_x = 512; sc.render.resolution_y = 640; sc.render.film_transparent = False
    for ob in bpy.data.objects:
        if ob.type == "MESH":
            for m in ob.modifiers:
                if m.type == "SUBSURF": m.show_render = False
    rig.animation_data_create()
    out = []
    for a in ACTS:
        act = bpy.data.actions.get(a)
        if not act: out.append((a, "missing")); continue
        rig.animation_data.action = act
        try:
            if rig.animation_data.action_slot is None and len(act.slots): rig.animation_data.action_slot = act.slots[0]
        except Exception: pass
        f = int(act.frame_range[0]); sc.frame_set(f)
        for view, loc in (("front", (0.0, -4.2, 1.0)), ("side", (4.2, -0.6, 1.0))):
            cam.location = loc; look_at(cam, (0, 0, 0.85))
            sc.render.filepath = os.path.join(OUT, f"{a}_{view}.png")
            bpy.ops.render.render(write_still=True)
        out.append((a, "ok"))
    return {"renders": out, "controls": info}
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
