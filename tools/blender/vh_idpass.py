"""Object-ID renders: which objects are visible (and how much) from the viewer spot. Args: <outdir> <views.json>"""
import bpy, json, os, sys, itertools
from mathutils import Vector
import numpy as np
argv = sys.argv[sys.argv.index("--") + 1:]; OUT = argv[0]; VIEWS = json.load(open(argv[1]))
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sh = sc.display.shading
sh.light = "FLAT"; sh.color_type = "OBJECT"; sh.show_cavity = False; sh.show_shadows = False; sh.show_specular_highlight = False
sc.display.render_aa = "OFF"; sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"
sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_depth = "8"
obs = [o for o in bpy.data.objects if o.type == "MESH"]
L = 10; levels = [i / (L - 1) for i in range(L)]
pal = list(itertools.product(levels, levels, levels))[1:]
def lin(c): return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
for o, c in zip(obs, pal):
    o.color = (lin(c[0]), lin(c[1]), lin(c[2]), 1)
P = np.array(pal[:len(obs)]) * 255
res = {}
for v in VIEWS:
    cd = bpy.data.cameras.new(v["name"]); cd.lens = v.get("lens", 16); cd.clip_start = 0.05
    co = bpy.data.objects.new(v["name"], cd); sc.collection.objects.link(co); co.location = v["loc"]
    co.rotation_euler = (Vector(v["look"]) - Vector(v["loc"])).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co; sc.render.resolution_x, sc.render.resolution_y = 640, 400
    fp = os.path.join(OUT, "id_" + v["name"] + ".png"); sc.render.filepath = fp; bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(fp); px = np.array(img.pixels[:]).reshape(-1, 4)[:, :3] * 255
    keep = px.sum(1) > 1
    idx = np.argmin(((px[keep][:, None, :] - P[None, :, :]) ** 2).sum(2), axis=1)
    cnt = np.bincount(idx, minlength=len(obs))
    res[v["name"]] = {obs[i].name: round(float(cnt[i]) / px.shape[0] * 100, 2) for i in np.argsort(-cnt) if cnt[i] > 0}
json.dump(res, open(os.path.join(OUT, "visible.json"), "w"), indent=0)
print("@@JSON@@" + json.dumps({k: list(v.items())[:12] for k, v in res.items()}))
