"""Procedural living room for the Living Room of Memories test scene.

Blender coords: Z up. Exported glTF is Y up with Blender -Y -> glTF +Z (toward the viewer).
The viewer stands at the origin looking toward +Y (Blender) == -Z (glTF/PICO).
Tia's sit point (front of the couch, centre) is at Blender (0, SIT_Y, 0).
Named nodes the app looks up: Couch, Lamp, LampShade, Photo_1..3, PhotoSide, Door, SitPoint, EnterPoint.
"""
import bpy, bmesh, json, math, os, random
import numpy as np
from mathutils import Vector

OUT_GLB = r"V:\PICO\assets-src\room\out\room.glb"
OUT_BLEND = r"V:\PICO\assets-src\room\room.blend"
TEX = r"V:\PICO\assets-src\room\tex"
SIT_Y = 2.0
ROOM_W, ROOM_D_FRONT, ROOM_D_BACK, ROOM_H = 6.0, -2.6, 3.0, 2.7
random.seed(7)
os.makedirs(TEX, exist_ok=True); os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)

def srgb(h):
    h = h.lstrip("#"); c = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c) + (1.0,)

MATS = {}
def mat(name, color, rough=0.8, emit=None, emit_strength=0.0, image=None, metallic=0.0):
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name)
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    p.inputs["Base Color"].default_value = srgb(color) if isinstance(color, str) else color
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metallic
    if image:
        t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(image, check_existing=True)
        m.node_tree.links.new(t.outputs["Color"], p.inputs["Base Color"])
    if emit:
        p.inputs["Emission Color"].default_value = srgb(emit)
        p.inputs["Emission Strength"].default_value = emit_strength
    MATS[name] = m
    return m

COLL = bpy.data.collections.new("Room"); bpy.context.scene.collection.children.link(COLL)
def link(ob):
    COLL.objects.link(ob); return ob

def cube(name, size, loc, m, bevel=0.0, segs=3, parent=None, rot=None):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new(); bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segs, affect="EDGES", profile=0.5)
    bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = bevel > 0
    ob = link(bpy.data.objects.new(name, me)); ob.location = loc
    if rot: ob.rotation_euler = rot
    me.materials.append(m)
    if parent: ob.parent = parent
    return ob

def cyl(name, r, h, loc, m, verts=24, r2=None, parent=None, caps=True):
    me = bpy.data.meshes.new(name); bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=h)
    bm.to_mesh(me); bm.free()
    for p in me.polygons: p.use_smooth = True
    ob = link(bpy.data.objects.new(name, me)); ob.location = loc; me.materials.append(m)
    if parent: ob.parent = parent
    return ob

def plane(name, w, h, loc, rot, m, uv_scale=(1, 1), parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-w/2, -h/2, 0), (w/2, -h/2, 0), (w/2, h/2, 0), (-w/2, h/2, 0)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for i, c in enumerate([(0, 0), (uv_scale[0], 0), (uv_scale[0], uv_scale[1]), (0, uv_scale[1])]):
        uv.data[i].uv = c
    ob = link(bpy.data.objects.new(name, me)); ob.location = loc; ob.rotation_euler = rot; me.materials.append(m)
    if parent: ob.parent = parent
    return ob

def empty(name, loc):
    e = bpy.data.objects.new(name, None); e.location = loc; link(e); return e

# ------------------------------------------------------------------ textures
def save_img(name, arr):
    h, w, _ = arr.shape
    img = bpy.data.images.new(name, w, h, alpha=False)
    rgba = np.concatenate([arr, np.ones((h, w, 1), np.float32)], axis=2)
    img.pixels.foreach_set(rgba[::-1].ravel().astype(np.float32))
    path = os.path.join(TEX, name + ".jpg")
    img.file_format = "JPEG"; img.filepath_raw = path; img.save(filepath=path, quality=90)
    bpy.data.images.remove(img)
    return path

def wood_floor():
    n = 1024; rng = np.random.default_rng(3)
    img = np.zeros((n, n, 3), np.float32)
    planks = 8; pw = n // planks
    base = np.array([0.36, 0.22, 0.13])
    for i in range(planks):
        col = base * rng.uniform(0.82, 1.15) + rng.uniform(-0.02, 0.02, 3)
        y = np.arange(n)[:, None]; x = np.arange(pw)[None, :]
        grain = 0.06 * np.sin((y / n * 40 + rng.uniform(0, 6)) + 3 * np.sin(x / pw * 3 + i)) + rng.normal(0, 0.015, (n, pw))
        block = np.clip(col[None, None, :] * (1 + grain[..., None]), 0, 1)
        off = rng.integers(0, n)
        seam = np.ones((n, 1)); seam[(np.arange(n) + off) % n < 3] = 0.55
        block = block * seam[..., None]
        img[:, i * pw:(i + 1) * pw] = block
        img[:, i * pw:i * pw + 2] *= 0.55
    return save_img("floor_wood", img)

def rug():
    w, h = 768, 512; y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.array([0.55, 0.20, 0.16]); border = np.array([0.82, 0.70, 0.52]); inner = np.array([0.20, 0.25, 0.35])
    img = np.ones((h, w, 3), np.float32) * base
    b = 40; m = (x < b) | (x > w - b) | (y < b) | (y > h - b)
    img[m] = border
    m2 = ((x > b + 18) & (x < w - b - 18) & (y > b + 18) & (y < h - b - 18)) & (((x - w / 2) ** 2 / 200 ** 2 + (y - h / 2) ** 2 / 120 ** 2) < 1)
    img[m2] = inner
    diamond = (np.abs(x - w / 2) / 90 + np.abs(y - h / 2) / 55) < 1
    img[diamond] = border
    img *= (1 + np.random.default_rng(1).normal(0, 0.04, (h, w, 1))).astype(np.float32)
    return save_img("rug", np.clip(img, 0, 1))

def painting(name, top, bottom, sun=None, horizon=0.55, w=512, h=384):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); t = y / h
    a, b = np.array(srgb(top)[:3]), np.array(srgb(bottom)[:3])
    img = a[None, None, :] * (1 - t[..., None]) + b[None, None, :] * t[..., None]
    if sun:
        d = np.sqrt((x - sun[0] * w) ** 2 + (y - sun[1] * h) ** 2)
        img += (np.exp(-d / 30)[..., None] * np.array([1.0, 0.85, 0.5]))
    hz = t > horizon
    img[hz] = img[hz] * 0.6 + np.array(srgb("#c9b28a")[:3]) * 0.4
    # linear -> srgb for saving
    img = np.clip(img, 0, 1); img = np.where(img <= 0.0031308, img * 12.92, 1.055 * img ** (1 / 2.4) - 0.055)
    return save_img(name, img.astype(np.float32))

def run():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    floor_tex = wood_floor(); rug_tex = rug()
    p_beach = painting("photo_beach", "#7fb7e6", "#1f6fa8", sun=(0.75, 0.25), horizon=0.6)
    p_garden = painting("photo_garden", "#f2d6a2", "#4f7a3a", sun=(0.3, 0.3), horizon=0.5)
    p_wedding = painting("photo_wedding", "#e8e0d5", "#a89a8a", horizon=0.9)
    p_art = painting("wall_art", "#f0c58e", "#5a7f9a", sun=(0.62, 0.42), horizon=0.62, w=768, h=384)

    m_wall = mat("Wall", "#e9e2d6", 0.95); m_accent = mat("WallAccent", "#9fae9a", 0.95)
    m_ceiling = mat("Ceiling", "#f3efe8", 0.95); m_base = mat("Baseboard", "#f6f3ee", 0.6)
    m_floor = mat("FloorWood", "#ffffff", 0.55, image=floor_tex)
    m_couch = mat("CouchFabric", "#4f6f73", 0.9); m_cush = mat("CushionFabric", "#5b7d80", 0.92)
    m_wood = mat("DarkWood", "#3b2618", 0.5); m_light_wood = mat("LightWood", "#9a7350", 0.55)
    m_mustard = mat("PillowMustard", "#c8962e", 0.9); m_cream = mat("PillowCream", "#e7dcc7", 0.9)
    m_brass = mat("Brass", "#b08d57", 0.35, metallic=0.8); m_shade = mat("LampShade", "#f4e6cc", 0.8, emit="#ffd9a0", emit_strength=0.0)
    m_rug = mat("Rug", "#ffffff", 0.95, image=rug_tex)
    m_frame = mat("FrameWood", "#2b1d14", 0.45); m_mat_white = mat("PhotoMat", "#f4f1ea", 0.8)
    m_pot = mat("PlantPot", "#c9b9a6", 0.7); m_leaf = mat("Leaf", "#3f6b3a", 0.7)
    m_window = mat("WindowView", "#ffffff", 0.9, emit="#cfe3f5", emit_strength=1.2)
    m_curtain = mat("Curtain", "#d8cbb4", 0.95); m_door = mat("Door", "#d9d2c4", 0.6); m_dark = mat("Hallway", "#55504a", 0.95)
    book_cols = ["#8c3b2f", "#2f4f6f", "#c9a96e", "#4c6b3c", "#6a4f7a", "#d9d2c4", "#a35d3a"]

    W2 = ROOM_W / 2
    # floor / ceiling
    plane("Floor", ROOM_W, ROOM_D_BACK - ROOM_D_FRONT, (0, (ROOM_D_BACK + ROOM_D_FRONT) / 2, 0), (0, 0, 0), m_floor, uv_scale=(ROOM_W, ROOM_D_BACK - ROOM_D_FRONT))
    plane("Ceiling", ROOM_W, ROOM_D_BACK - ROOM_D_FRONT, (0, (ROOM_D_BACK + ROOM_D_FRONT) / 2, ROOM_H), (math.pi, 0, 0), m_ceiling)
    # walls (thin boxes so both sides render)
    cube("WallBack", (ROOM_W, 0.1, ROOM_H), (0, ROOM_D_BACK + 0.05, ROOM_H / 2), m_accent)
    cube("WallFront", (ROOM_W, 0.1, ROOM_H), (0, ROOM_D_FRONT - 0.05, ROOM_H / 2), m_wall)
    cube("WallRight", (0.1, ROOM_D_BACK - ROOM_D_FRONT, ROOM_H), (W2 + 0.05, (ROOM_D_BACK + ROOM_D_FRONT) / 2, ROOM_H / 2), m_wall)
    # left wall with a door opening at y in [0.55, 1.45], height 2.1
    DY0, DY1, DH = 0.55, 1.45, 2.1
    cube("WallLeftA", (0.1, DY0 - ROOM_D_FRONT, ROOM_H), (-W2 - 0.05, (DY0 + ROOM_D_FRONT) / 2, ROOM_H / 2), m_wall)
    cube("WallLeftB", (0.1, ROOM_D_BACK - DY1, ROOM_H), (-W2 - 0.05, (ROOM_D_BACK + DY1) / 2, ROOM_H / 2), m_wall)
    cube("WallLeftTop", (0.1, DY1 - DY0, ROOM_H - DH), (-W2 - 0.05, (DY0 + DY1) / 2, DH + (ROOM_H - DH) / 2), m_wall)
    # hallway box behind the door
    cube("HallFloor", (1.6, 1.4, 0.02), (-W2 - 0.9, 1.0, -0.01), mat("HallFloorWood", "#5a3a22", 0.6))
    cube("HallBack", (0.1, 1.4, DH + 0.1), (-W2 - 1.7, 1.0, DH / 2), m_dark)
    cube("HallSideA", (1.6, 0.1, DH + 0.1), (-W2 - 0.9, 0.3, DH / 2), m_dark)
    cube("HallSideB", (1.6, 0.1, DH + 0.1), (-W2 - 0.9, 1.7, DH / 2), m_dark)
    cube("HallTop", (1.6, 1.4, 0.1), (-W2 - 0.9, 1.0, DH + 0.05), m_dark)
    for nm, y in (("DoorFrameA", DY0 - 0.03), ("DoorFrameB", DY1 + 0.03)):
        cube(nm, (0.16, 0.06, DH), (-W2, y, DH / 2), m_base)
    cube("DoorFrameTop", (0.16, DY1 - DY0 + 0.12, 0.06), (-W2, (DY0 + DY1) / 2, DH + 0.03), m_base)
    door = cube("Door", (0.85, 0.04, 2.05), (-W2 - 0.03, DY0 + 0.02, 1.025), m_door, bevel=0.005, segs=1)
    door.location = (-W2 - 0.45, DY0 + 0.04, 1.025); door.rotation_euler = (0, 0, 0)
    # baseboards
    cube("BaseBack", (ROOM_W, 0.02, 0.1), (0, ROOM_D_BACK - 0.01, 0.05), m_base)
    cube("BaseRight", (0.02, ROOM_D_BACK - ROOM_D_FRONT, 0.1), (W2 - 0.01, (ROOM_D_BACK + ROOM_D_FRONT) / 2, 0.05), m_base)
    # window on the back wall (right of the couch) with curtains
    cube("WindowFrame", (1.3, 0.08, 1.5), (1.95, ROOM_D_BACK - 0.02, 1.45), m_base, bevel=0.01, segs=1)
    plane("WindowView", 1.15, 1.35, (1.95, ROOM_D_BACK - 0.065, 1.45), (math.pi / 2, 0, math.pi), m_window)
    cube("WindowMullion", (0.04, 0.03, 1.35), (1.95, ROOM_D_BACK - 0.08, 1.45), m_base)
    cube("CurtainL", (0.35, 0.06, 2.3), (1.15, ROOM_D_BACK - 0.12, 1.25), m_curtain, bevel=0.02)
    cube("CurtainR", (0.35, 0.06, 2.3), (2.75, ROOM_D_BACK - 0.12, 1.25), m_curtain, bevel=0.02)

    # ------------------------------------------------ couch (fitted to Tia's seat pose)
    couch = empty("Couch", (0, SIT_Y, 0))
    CW = 2.1
    cube("CouchBase", (CW, 0.78, 0.30), (0, 0.44, 0.22), m_couch, bevel=0.03, parent=couch)
    for i, x in enumerate((-0.66, 0.0, 0.66)):
        cube(f"SeatCushion{i+1}", (0.64, 0.56, 0.12), (x, 0.36, 0.40), m_cush, bevel=0.045, parent=couch)
        bc = cube(f"BackCushion{i+1}", (0.62, 0.20, 0.42), (x, 0.62, 0.66), m_cush, bevel=0.07, parent=couch)
        bc.rotation_euler = (math.radians(-10), 0, 0)
    cube("CouchBack", (CW, 0.16, 0.56), (0, 0.80, 0.56), m_couch, bevel=0.04, parent=couch)
    for s in (-1, 1):
        cube(f"CouchArm{'L' if s < 0 else 'R'}", (0.18, 0.80, 0.62), (s * (CW / 2 + 0.07), 0.42, 0.37), m_couch, bevel=0.05, parent=couch)
        for y in (0.10, 0.76):
            cyl(f"CouchLeg_{s}_{y}", 0.025, 0.07, (s * (CW / 2 + 0.05), y, 0.035), m_wood, verts=10, parent=couch)
    p1 = cube("PillowMustard", (0.42, 0.14, 0.40), (-0.78, 0.50, 0.62), m_mustard, bevel=0.08, parent=couch); p1.rotation_euler = (math.radians(-14), 0, math.radians(8))
    p2 = cube("PillowCream", (0.40, 0.14, 0.38), (0.80, 0.50, 0.62), m_cream, bevel=0.08, parent=couch); p2.rotation_euler = (math.radians(-14), 0, math.radians(-6))
    empty("SitPoint", (0, SIT_Y, 0))

    # rug
    plane("Rug", 2.6, 1.7, (0, SIT_Y - 0.55, 0.004), (0, 0, 0), m_rug)

    # floor lamp (left of couch)
    lamp = empty("Lamp", (-1.45, SIT_Y + 0.35, 0))
    cyl("LampBase", 0.16, 0.03, (0, 0, 0.015), m_brass, parent=lamp)
    cyl("LampPole", 0.012, 1.45, (0, 0, 0.75), m_brass, verts=10, parent=lamp)
    cyl("LampShade", 0.24, 0.30, (0, 0, 1.55), m_shade, verts=28, r2=0.16, parent=lamp, caps=False)
    empty("LampLight", (-1.45, SIT_Y + 0.35, 1.5))

    # side table (right of couch) with a framed photo
    st = empty("SideTable", (1.42, SIT_Y + 0.30, 0))
    cyl("SideTableTop", 0.26, 0.03, (0, 0, 0.56), m_light_wood, verts=32, parent=st)
    cyl("SideTableLeg", 0.03, 0.54, (0, 0, 0.28), m_light_wood, verts=10, parent=st)
    cyl("SideTableFoot", 0.18, 0.02, (0, 0, 0.01), m_light_wood, verts=24, parent=st)
    ph = empty("PhotoSide", (1.40, SIT_Y + 0.28, 0.575))
    fr = cube("PhotoSideFrame", (0.20, 0.025, 0.25), (0, 0, 0.125), m_frame, bevel=0.004, segs=1, parent=ph); fr.rotation_euler = (math.radians(-12), 0, math.radians(-20))
    pic = plane("PhotoSideImage", 0.16, 0.20, (0, -0.014, 0.0), (math.pi / 2, 0, 0), mat("PhotoBeachSmall", "#ffffff", 0.6, image=p_beach), parent=fr)

    # shelf on the right wall with books and three photos (interactive)
    sh = empty("Shelf", (W2 - 0.18, 0.9, 0))
    for side in (-1, 1):
        cube(f"ShelfSide{side}", (0.32, 0.03, 1.8), (0, side * 0.6, 0.9), m_light_wood, parent=sh)
    for k, z in enumerate((0.02, 0.45, 0.9, 1.35, 1.78)):
        cube(f"ShelfBoard{k}", (0.32, 1.2, 0.03), (0, 0, z), m_light_wood, parent=sh)
    y = -0.55
    while y < 0.1:
        t = random.uniform(0.03, 0.06); hgt = random.uniform(0.22, 0.32)
        cube(f"Book_{y:.2f}", (0.22, t, hgt), (0.02, y + t / 2, 0.465 + hgt / 2), mat("Book" + str(int(y * 100)), random.choice(book_cols), 0.8), parent=sh)
        y += t + 0.005
    photos = [("Photo_1", p_beach, 0.92), ("Photo_2", p_garden, 1.37), ("Photo_3", p_wedding, 0.92)]
    for i, (nm, img, z) in enumerate(photos):
        yy = [0.30, -0.25, -0.30][i] if i != 2 else 0.35
        if i == 2: z = 1.37; yy = 0.30
        if i == 1: yy = -0.25
        g = empty(nm, (W2 - 0.20, 0.9 + yy, z + 0.015))
        f = cube(nm + "_Frame", (0.03, 0.22, 0.28), (0, 0, 0.14), m_frame, bevel=0.004, segs=1, parent=g)
        f.rotation_euler = (0, math.radians(-10), 0)
        plane(nm + "_Image", 0.18, 0.23, (-0.016, 0, 0), (math.pi / 2, 0, -math.pi / 2), mat("PhotoImg" + str(i), "#ffffff", 0.6, image=img), parent=f)

    # wall art above couch
    art = empty("WallArt", (0, ROOM_D_BACK - 0.03, 1.55))
    cube("WallArtFrame", (1.3, 0.04, 0.66), (0, 0, 0), m_frame, bevel=0.006, segs=1, parent=art)
    plane("WallArtImage", 1.22, 0.58, (0, -0.022, 0), (math.pi / 2, 0, 0), mat("WallArtImg", "#ffffff", 0.7, image=p_art), parent=art)

    # plant in the back-left corner
    pl = empty("Plant", (-2.55, 2.55, 0))
    cyl("PlantPot", 0.20, 0.42, (0, 0, 0.21), m_pot, r2=0.16, parent=pl)
    for k in range(9):
        a = k / 9 * 2 * math.pi; r = random.uniform(0.08, 0.2)
        lf = cyl(f"Leaf{k}", 0.06, random.uniform(0.6, 1.0), (math.cos(a) * r, math.sin(a) * r, 0.75), m_leaf, verts=6, r2=0.0, parent=pl)
        lf.rotation_euler = (math.cos(a) * 0.35, -math.sin(a) * 0.35, a)

    empty("EnterPoint", (-W2 - 0.9, 1.0, 0))
    empty("ViewerPoint", (0, 0, 0))

    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in bpy.data.objects if o.type == "MESH")
    for o in bpy.context.view_layer.objects: o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format="GLB", use_selection=False, export_apply=True, export_yup=True,
                              export_animations=False, export_image_format="AUTO", export_cameras=False, export_lights=False,
                              export_materials="EXPORT")
    return {"tris": tris, "objects": len(bpy.data.objects), "glb_bytes": os.path.getsize(OUT_GLB)}

if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
