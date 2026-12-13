"""Import the VH OBJ (3ds Max, cm, Y-up), scale to metres, save vh_raw.blend, dump per-object stats,
render a top-down plan (cut at 2.2 m) with random colours. Args: <obj> <outdir>"""
import bpy, json, os, sys, time
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]; OBJ, OUT = argv[0], argv[1]
t = time.time()
bpy.ops.wm.obj_import(filepath=OBJ, global_scale=0.01, forward_axis="NEGATIVE_Z", up_axis="Y")
t_imp = time.time() - t
obs = [o for o in bpy.data.objects if o.type == "MESH"]
stats = []
for o in obs:
    bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
    mn = [min(v[i] for v in bb) for i in range(3)]; mx = [max(v[i] for v in bb) for i in range(3)]
    stats.append({"name": o.name, "tris": sum(len(p.vertices) - 2 for p in o.data.polygons),
                  "uv": len(o.data.uv_layers) > 0, "min": [round(v, 3) for v in mn], "max": [round(v, 3) for v in mx]})
json.dump(stats, open(os.path.join(OUT, "objects_m.json"), "w"))
allmn = [min(s["min"][i] for s in stats) for i in range(3)]; allmx = [max(s["max"][i] for s in stats) for i in range(3)]
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "vh_raw.blend"))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sh = sc.display.shading
sh.light = "STUDIO"; sh.color_type = "RANDOM"; sh.show_cavity = True
sc.render.image_settings.file_format = "PNG"
cx, cy = (allmn[0] + allmx[0]) / 2, (allmn[1] + allmx[1]) / 2
span = max(allmx[0] - allmn[0], allmx[1] - allmn[1]) * 1.02
cd = bpy.data.cameras.new("Plan"); cd.type = "ORTHO"; cd.ortho_scale = span; cd.clip_start = 20 - 2.2; cd.clip_end = 40
co = bpy.data.objects.new("Plan", cd); sc.collection.objects.link(co); co.location = (cx, cy, 20); co.rotation_euler = (0, 0, 0)
sc.camera = co; sc.render.resolution_x = 1600; sc.render.resolution_y = int(1600 * (allmx[1] - allmn[1]) / (allmx[0] - allmn[0]) * 1.0) if allmx[0] - allmn[0] >= allmx[1] - allmn[1] else 1600
sc.render.filepath = os.path.join(OUT, "plan.png"); bpy.ops.render.render(write_still=True)
print("@@JSON@@" + json.dumps({"import_s": round(t_imp, 1), "objects": len(obs), "tris": sum(s["tris"] for s in stats),
      "with_uv": sum(s["uv"] for s in stats), "bbox_min": [round(v, 2) for v in allmn], "bbox_max": [round(v, 2) for v in allmx],
      "plan": {"cx": cx, "cy": cy, "span": span, "w": sc.render.resolution_x, "h": sc.render.resolution_y}}))
