"""Build the app's living room from the VH model (vh_raw.blend: metres, Z-up, as imported).

blender -b vh_raw.blend --python-exit-code 1 -P vh_build.py -- <out.glb> <texdir> <outdir> <visible.json>

- keeps the house, drops the yard/backdrops
- turns the room's armchair to face the sofa and puts it at the viewer spot (the user's chair, back to the
  TV wall), scaled 0.95 so it clears the coffee table
- writes <out>.json beside the GLB: walkable floor tiles (0.5 m, flood-filled from the kitchen path),
  the chair's seat, facing and tap box, all in app coordinates
- caps polygon counts per object (the source is 10 M triangles)
- gives everything a material (the OBJ came through with none): explicit list + rules
- planar-UVs the floors with a generated oak texture, the rug with a wool texture
- re-centres: viewer at the origin facing the sofa (glTF -Z), Tia's seat 1.64 m ahead
- joins into one mesh (one draw call per material), exports GLB, saves vh_built.blend,
  writes measurements (seat height/edge, path clearance) and Eevee preview shots
"""
import bpy, bmesh, hashlib, json, math, os, sys
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:]
OUT_GLB, TEX, OUT, VIS = argv[0], argv[1], argv[2], argv[3]
VX, VY = 20.5, 13.0          # viewer spot (source coords), level with the seat
SIT = (22.14, 13.0)          # Tia's sit point: 8 cm in front of the seat edge (x 22.22), centred on a seat tuft
PATH = [(20.7, 18.2), (20.75, 16.6), (21.85, 15.4), (21.85, 14.15), (22.0, 13.7), SIT]
vis = {}
for d in json.load(open(VIS)).values():
    for n, p in d.items():
        vis[n] = vis.get(n, 0) + p
KEEP_BOX = (10.0, 9.9, 26.0, 21.5)
rep = {}


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def bbox(o):
    bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
    return Vector([min(v[i] for v in bb) for i in range(3)]), Vector([max(v[i] for v in bb) for i in range(3)])


def tris(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


# ------------------------------------------------------------------ 1. crop
dropped = 0
for o in list(bpy.data.objects):
    if o.type != "MESH":
        continue
    mn, mx = bbox(o)
    c = (mn + mx) / 2
    if (o.name in ("Cube", "Box2138775991", "Box2138775992") or o.name.startswith("_forest_template")
            or not (KEEP_BOX[0] < c.x < KEEP_BOX[2] and KEEP_BOX[1] < c.y < KEEP_BOX[3])):
        bpy.data.objects.remove(o); dropped += 1
rep["dropped"] = dropped

# ------------------------------------------------------------------ 2. the user's chair
# The room's armchair becomes the chair the user sits in: turned to face the sofa (east, +X), back to the TV
# wall, centred on the viewer row. Which way it faces is read from the geometry (the back is the tall side).
CHAIR = "2883_model_001"
CHAIR_SCALE = 0.95
TV_WALL_X = 20.15            # front face of the TV wall unit
ch = bpy.data.objects[CHAIR]
bpy.context.view_layer.update()


def verts_world(o):
    mw = o.matrix_world
    return [mw @ v.co for v in o.data.vertices]


vs = verts_world(ch)
mn = Vector([min(v[i] for v in vs) for i in range(3)]); mx = Vector([max(v[i] for v in vs) for i in range(3)])
c = (mn + mx) / 2
# the back: the side whose outer band (25 % of the depth) reaches highest
bands = {"N": [v.z for v in vs if v.y > mx.y - 0.25 * (mx.y - mn.y)], "S": [v.z for v in vs if v.y < mn.y + 0.25 * (mx.y - mn.y)],
         "E": [v.z for v in vs if v.x > mx.x - 0.25 * (mx.x - mn.x)], "W": [v.z for v in vs if v.x < mn.x + 0.25 * (mx.x - mn.x)]}
back = max(bands, key=lambda k: sorted(bands[k])[int(len(bands[k]) * 0.98)] if bands[k] else -1)
# rotation (about Z, degrees) that puts the back on the west side
turn = {"N": 90.0, "W": 0.0, "S": -90.0, "E": 180.0}[back]
R = Matrix.Translation(c) @ Matrix.Rotation(math.radians(turn), 4, "Z") @ Matrix.Scale(CHAIR_SCALE, 4) @ Matrix.Translation(-c)
ch.matrix_world = R @ ch.matrix_world
bpy.context.view_layer.update()
vs = verts_world(ch)
mn = Vector([min(v[i] for v in vs) for i in range(3)]); mx = Vector([max(v[i] for v in vs) for i in range(3)])
ch.matrix_world = Matrix.Translation((TV_WALL_X + 0.02 - mn.x, VY - (mn.y + mx.y) / 2, -mn.z)) @ ch.matrix_world
bpy.context.view_layer.update()
vs = verts_world(ch)
cmn = Vector([min(v[i] for v in vs) for i in range(3)]); cmx = Vector([max(v[i] for v in vs) for i in range(3)])
rep["chair"] = {"back_was": back, "turn_deg": turn, "min": [round(v, 3) for v in cmn], "max": [round(v, 3) for v in cmx]}

# ------------------------------------------------------------------ 3. measurements (before decimation)
sc = bpy.context.scene
dg = bpy.context.evaluated_depsgraph_get()


def down(x, y, z0=1.2):
    hit, loc, n, i, ob, m = sc.ray_cast(dg, Vector((x, y, z0)), Vector((0, 0, -1)))
    return (round(loc.z, 3), ob.name) if hit else (None, None)


seat = {}
for yy in (13.0, 13.3, 13.6):
    prof = [(round(21.9 + k * 0.04, 2), *down(21.9 + k * 0.04, yy)) for k in range(40)]
    front = next((x for x, z, n in prof if n == "T109TPD_006" and z and z > 0.25), None)
    zs = sorted(z for x, z, n in prof if n == "T109TPD_006" and front and front + 0.08 <= x <= front + 0.5 and z)
    seat[str(yy)] = {"front_x": front, "seat_z_median": zs[len(zs) // 2] if zs else None,
                     "profile": [(x, z) for x, z, n in prof if n == "T109TPD_006"][::3]}
rep["seat"] = seat
clear = []
for (ax, ay), (bx, by) in zip(PATH, PATH[1:]):
    L = math.hypot(bx - ax, by - ay); nx, ny = -(by - ay) / L, (bx - ax) / L; worst = (0.0, None, None)
    for k in range(int(L / 0.05) + 1):
        t = k * 0.05 / L; x, y = ax + (bx - ax) * t, ay + (by - ay) * t
        for off in (-0.18, -0.09, 0, 0.09, 0.18):
            z, n = down(x + nx * off, y + ny * off, 1.9)
            if z is not None and z > worst[0] and n not in ("Box2131643590",):
                worst = (z, n, (round(x + nx * off, 2), round(y + ny * off, 2)))
    clear.append({"seg": [(ax, ay), (bx, by)], "max_z": worst})
rep["path_clearance"] = clear

# chair seat: highest point of the cushion near the middle, 5 cm toward the back
seat_x, seat_y = (cmn.x + cmx.x) / 2 - 0.05, VY
zs = []
for dx in (-0.08, 0, 0.08):
    for dy in (-0.1, 0, 0.1):
        hit, loc, n, i, ob, m = sc.ray_cast(dg, Vector((seat_x + dx, seat_y + dy, 1.2)), Vector((0, 0, -1)))
        if hit and ob.name == CHAIR: zs.append(loc.z)
seat_z = sorted(zs)[len(zs) // 2] if zs else 0.40
rep["chair"]["seat"] = [round(seat_x, 3), round(seat_y, 3), round(seat_z, 3)]

# walkable floor tiles (0.5 m grid in app coordinates, the origin on a tile centre)
floorish = {o.name for o in bpy.data.objects if o.type == "MESH" and bbox(o)[1].z < 0.12}
overhead = {o.name for o in bpy.data.objects if o.type == "MESH" and bbox(o)[0].z > 1.0}


def solid(x, y):
    """First thing below head height at (x, y), skipping lamps and anything else hung from above."""
    z = 2.2
    for _ in range(12):
        hit, loc, n, i, ob, m = sc.ray_cast(dg, Vector((x, y, z)), Vector((0, 0, -1)))
        if not hit: return None
        if ob.name in overhead: z = loc.z - 0.002; continue
        return ob.name, loc.z
    return None


def free(x, y):
    h = solid(x, y)
    return h is not None and h[0] in floorish and h[1] < 0.12


def walkable(x, y, r=0.2):
    return all(free(x + dx, y + dy) for dx, dy in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r)))


TILE = 0.5
LIVING_X_MIN = 19.7       # the open-plan living room, dining and kitchen; not the hall and rooms west of the TV wall
src = lambda ax, az: (VX - az, VY - ax)                 # app (x, z) -> source (x, y)
cells = {}
for i in range(int((VY - KEEP_BOX[3]) / TILE) - 1, int((VY - KEEP_BOX[1]) / TILE) + 2):
    for k in range(int((VX - KEEP_BOX[2]) / TILE) - 1, int((VX - KEEP_BOX[0]) / TILE) + 2):
        x, y = src(i * TILE, k * TILE)
        if LIVING_X_MIN <= x < KEEP_BOX[2] and KEEP_BOX[1] < y < KEEP_BOX[3] and walkable(x, y):
            cells[(i, k)] = True
# keep only what joins the walkway grandma comes in by (no tiles outside the walls)
sx, sy = PATH[1]
seed = min(cells, key=lambda c: (src(c[0] * TILE, c[1] * TILE)[0] - sx) ** 2 + (src(c[0] * TILE, c[1] * TILE)[1] - sy) ** 2)
keep, todo = {seed}, [seed]
while todo:
    i, k = todo.pop()
    for di, dk in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nb = (i + di, k + dk)
        if nb in cells and nb not in keep and free(*src((i + di / 2) * TILE, (k + dk / 2) * TILE)):
            keep.add(nb); todo.append(nb)
walk = sorted([round(i * TILE, 2), round(k * TILE, 2)] for i, k in keep)
rep["walk"] = {"candidates": len(cells), "kept": len(walk)}

# chair in app coordinates: seat point, facing (yaw about +Y; model +Z -> (sin, 0, cos)) and its tap box
app3 = lambda x, y, z: [round(VY - y, 3), round(z, 3), round(VX - x, 3)]
layout = {
    "tile": TILE,
    "walk": walk,
    "chair": {
        "seat": app3(seat_x, seat_y, seat_z),
        "facing_deg": 180.0,
        "box_center": app3((cmn.x + cmx.x) / 2, (cmn.y + cmx.y) / 2, (cmn.z + cmx.z) / 2),
        "box_size": [round(cmx.y - cmn.y, 3), round(cmx.z - cmn.z, 3), round(cmx.x - cmn.x, 3)],
    },
}
json.dump(layout, open(os.path.splitext(OUT_GLB)[0] + ".json", "w"), indent=1)

# ------------------------------------------------------------------ 4. polygon caps
# budget by how much of the object the viewer can see (object-ID renders in 5 directions, visible.json);
# small objects the viewer never sees are dropped
CAPS = {"T109TPD_006": 60000, "2883_model_001": 20000, "Tree_Hairs": 40000, "BANT": 12000,
        "FLOOR_LIGHT": 10000, "CUERPO_MADERA": 8000, "Minotti_Duvet_Sofa_023.003": 4000}
before = after = 0; hidden = 0
for o in [o for o in bpy.data.objects if o.type == "MESH"]:
    t = tris(o); before += t
    v = vis.get(o.name, 0); mn, mx = bbox(o)
    if o.name in CAPS: cap = CAPS[o.name]
    elif v == 0:
        if max(mx - mn) < 1.5:
            bpy.data.objects.remove(o); hidden += 1; continue
        cap = 1000
    elif v >= 2: cap = 8000
    elif v >= 0.3: cap = 4000
    elif v >= 0.05: cap = 2000
    else: cap = 1000
    if t > cap:
        m = o.modifiers.new("dec", "DECIMATE"); m.decimate_type = "COLLAPSE"; m.ratio = cap / t
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        old = o.data; o.modifiers.clear(); o.data = new; bpy.data.meshes.remove(old)
    after += tris(o)
rep["tris_before"], rep["tris_after"], rep["hidden_dropped"] = before, after, hidden

# ------------------------------------------------------------------ 5. materials
PAL = {  # name: (sRGB, roughness, metallic, emissive k)
    "wall": ((0.93, 0.91, 0.88), 0.9, 0, 0), "wall_accent": ((0.80, 0.76, 0.70), 0.9, 0, 0),
    "ceiling": ((0.96, 0.95, 0.93), 0.95, 0, 0), "skirting": ((0.95, 0.94, 0.92), 0.6, 0, 0),
    "tvwall": ((0.60, 0.65, 0.58), 0.8, 0, 0), "tv": ((0.03, 0.03, 0.035), 0.2, 0, 0),
    "sofa": ((0.82, 0.77, 0.69), 1.0, 0, 0), "walnut": ((0.36, 0.25, 0.18), 0.5, 0, 0),
    "oak": ((0.69, 0.54, 0.39), 0.55, 0, 0), "leather": ((0.60, 0.36, 0.21), 0.5, 0, 0),
    "terracotta": ((0.71, 0.40, 0.29), 0.9, 0, 0), "sheer": ((0.96, 0.95, 0.92), 0.9, 0, 0.35),
    "drape": ((0.79, 0.73, 0.64), 0.95, 0, 0), "window": ((0.92, 0.92, 0.91), 0.4, 0, 0.5),
    "rose_velvet": ((0.75, 0.57, 0.53), 0.85, 0, 0), "mustard": ((0.78, 0.62, 0.33), 0.85, 0, 0),
    "charcoal": ((0.23, 0.22, 0.21), 0.6, 0.2, 0), "black_metal": ((0.08, 0.08, 0.08), 0.4, 0.6, 0),
    "brass": ((0.78, 0.62, 0.38), 0.35, 1.0, 0), "steel": ((0.75, 0.75, 0.74), 0.3, 1.0, 0),
    "marble": ((0.92, 0.91, 0.88), 0.25, 0, 0), "kitchen_white": ((0.90, 0.88, 0.84), 0.6, 0, 0),
    "kitchen_green": ((0.33, 0.42, 0.36), 0.6, 0, 0), "ceramic": ((0.90, 0.87, 0.80), 0.35, 0, 0),
    "needles": ((0.17, 0.29, 0.16), 0.8, 0, 0), "trunk": ((0.35, 0.25, 0.17), 0.9, 0, 0),
    "orn_red": ((0.62, 0.10, 0.12), 0.3, 0.3, 0), "orn_gold": ((0.85, 0.66, 0.30), 0.3, 1.0, 0),
    "fire": ((1.0, 0.55, 0.2), 0.9, 0, 1.0), "plant": ((0.30, 0.42, 0.24), 0.8, 0, 0),
    "book_blue": ((0.27, 0.36, 0.47), 0.8, 0, 0), "book_ochre": ((0.75, 0.58, 0.30), 0.8, 0, 0),
    "door": ((0.93, 0.92, 0.90), 0.5, 0, 0),
}
EXPLICIT = {
    "ceiling": ["Line2065050829", "Line2065050830", "Line2065050831", "Box2138775993", "Box2138776000", "Box2138775990"],
    "skirting": ["Line012"],
    "tvwall": ["Object2113134117"], "wall_accent": ["Object2113134170"], "tv": ["Rectangle184", "02_Gaggenau_ceramic_4_areas_square"],
    "walnut": ["Object2113134218", "CUERPO_MADERA", "Line2065050834", "Object2113134206", "Stand"],
    "fire": ["FIREPLACE"], "oak": ["Object2113134208"],
    "sofa": ["T109TPD_006"], "leather": ["2883_model_001"], "terracotta": ["Minotti_Duvet_Sofa_023"],
    "book_blue": ["Minotti_Duvet_Sofa_023.001"], "book_ochre": ["Minotti_Duvet_Sofa_023.002"],
    "ceramic": ["Minotti_Duvet_Sofa_023.003", "TABLE_LIGHT", "TABLE_LIGHT001"],
    "sheer": ["Object014", "Object2113134120", "Object2113134134", "Object2113134135", "Object2113134136", "Object2113134212"],
    "window": ["Object023", "Object2113134131", "Double_winged_window_var006", "Object040", "Glass_061"],
    "rose_velvet": ["Plane0%d" % i for i in range(55, 63)], "mustard": ["Rectangle2133408962"],
    "charcoal": ["Object2113134157", "Object2113134168", "Object2113134169", "Object2113134078"],
    "brass": ["Object2113134209", "Object2113134210", "Object2113134217"],
    "black_metal": ["ISLAND_PENDANT", "WALL_LIGHT", "BANT", "FLOOR_LIGHT", "Rectangle2133408957",
                    "Rectangle2133408686", "Rectangle2133408866"],
    "kitchen_green": ["Object2113134107", "Object2113134035"],
    "marble": ["Box2138775896", "Object2113134037", "Object2113134077"],
    "kitchen_white": ["Object2113134215", "Object2113134216", "Object2113134214", "Object2113134213", "Object036",
                      "Object034", "Object2113134172", "Object2113134174", "Object2113134166", "Object2113134167",
                      "Object2113134130", "Object2113134222", "Radiator120_50", "Rectangle2133408725",
                      "Rectangle2133408726", "Rectangle2133408727", "Rectangle2133408728"],
    "steel": ["15_Miele_oven", "Samsung_RSH7ZNRS", "21_Blanco_Lantos_sink_1_bowl_400"],
    "needles": ["Tree_Hairs"], "trunk": ["Tree"],
    "wall": ["Object2113134162", "Rectangle2133408958", "Object021"],
}
NAME2MAT = {n: k for k, ns in EXPLICIT.items() for n in ns}
DECOR = ["ceramic", "walnut", "brass", "charcoal", "oak", "book_blue", "book_ochre", "terracotta", "plant"]
ARCH = {"Object020"}  # split per face: floor / ceiling / wall
mats = {}


def mat(key):
    if key in mats:
        return mats[key]
    m = bpy.data.materials.new("vh_" + key)
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    if key in ("floor", "rug"):
        img = bpy.data.images.load(os.path.join(TEX, "oak_floor.jpg" if key == "floor" else "rug.jpg"))
        t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image = img
        m.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
        b.inputs["Roughness"].default_value = 0.55 if key == "floor" else 1.0
        b.inputs["Metallic"].default_value = 0.0
    else:
        rgb, r, me, ek = PAL[key]
        b.inputs["Base Color"].default_value = (*[lin(c) for c in rgb], 1)
        b.inputs["Roughness"].default_value = r; b.inputs["Metallic"].default_value = me
        if ek:
            b.inputs["Emission Color"].default_value = (*[lin(c) * ek for c in rgb], 1)
            b.inputs["Emission Strength"].default_value = 1.0
    mats[key] = m
    return m


def has_image(o):
    return any(n.type == "TEX_IMAGE" and n.image for m in o.data.materials if m and m.node_tree for n in m.node_tree.nodes)


def classify(o):
    if o.name in NAME2MAT:
        return NAME2MAT[o.name]
    n = o.name
    mn, mx = bbox(o); sz = mx - mn; c = (mn + mx) / 2
    if n.startswith("Curtains"): return "drape"
    if n.startswith("Ball_1"): return "orn_red"
    if n.startswith(("Ball_2", "Star")): return "orn_gold"
    if n.startswith(("Lira_PG", "Object21131341")) and 2.0 < sz.z < 2.2: return "door"
    if 20.1 < c.x < 21.4 and 10.4 < c.y < 11.7 and mx.z < 1.8 and max(sz) < 0.3:  # on the Christmas tree
        return ["orn_red", "orn_gold", "orn_red", "brass"][int(hashlib.md5(n.encode()).hexdigest(), 16) % 4]
    if mx.z < 0.02 and sz.x * sz.y > 1.5: return "floor"
    if mn.z > 2.3: return "ceiling" if sz.x * sz.y > 1.0 else "black_metal"
    if sz.z > 1.8 and min(sz.x, sz.y) < 0.15: return "wall"
    if max(sz) > 0.6: return "kitchen_white" if c.y > 16.9 else "oak"
    return DECOR[int(hashlib.md5(n.encode()).hexdigest(), 16) % len(DECOR)]


counts = {}
for o in [o for o in bpy.data.objects if o.type == "MESH"]:
    me = o.data
    me.materials.clear()
    if o.name in ARCH:
        for k in ("wall", "floor", "ceiling"):
            me.materials.append(mat(k))
        mw = o.matrix_world
        for p in me.polygons:
            nz = (mw.to_3x3() @ p.normal).normalized().z; cz = (mw @ p.center).z
            p.material_index = 1 if (nz > 0.9 and cz < 0.05) else 2 if (nz < -0.9 and cz > 2.3) else 0
        counts["arch"] = counts.get("arch", 0) + 1
        continue
    k = "tv" if has_image(o) else classify(o)  # the one textured face is the TV screen (a dark vignette)
    me.materials.append(mat(k))
    for p in me.polygons:
        p.material_index = 0
    counts[k] = counts.get(k, 0) + 1
rep["material_use"] = counts

# planar UVs: floors (2.4 m tile = the texture's 12 planks), rug (stretched to its box)
fl = mats.get("floor"); rg = mats.get("rug")
for o in [o for o in bpy.data.objects if o.type == "MESH"]:
    names = [m.name if m else "" for m in o.data.materials]
    is_rug = o.name == "Box2131643590"
    if is_rug:
        o.data.materials.clear(); o.data.materials.append(mat("rug")); names = ["vh_rug"]
    if "vh_floor" not in names and not is_rug:
        continue
    if not o.data.uv_layers:
        o.data.uv_layers.new(name="UVMap")
    bm = bmesh.new(); bm.from_mesh(o.data); uv = bm.loops.layers.uv.active
    mw = o.matrix_world; mn, mx = bbox(o)
    fi = names.index("vh_floor") if "vh_floor" in names else -1
    for f in bm.faces:
        for l in f.loops:
            co = mw @ l.vert.co
            if is_rug:
                l[uv].uv = ((co.x - mn.x) / max(mx.x - mn.x, 1e-3), (co.y - mn.y) / max(mx.y - mn.y, 1e-3))
            elif f.material_index == fi:
                l[uv].uv = (co.y / 2.4, co.x / 2.4)
    bm.to_mesh(o.data); bm.free()

# ------------------------------------------------------------------ 6. re-centre: viewer -> origin, sofa ahead (+Y Blender = -Z glTF)
M = Matrix.Rotation(math.radians(90), 4, "Z") @ Matrix.Translation((-VX, -VY, 0))
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
for o in meshes:
    o.matrix_world = M @ o.matrix_world
bpy.context.view_layer.update()
with bpy.context.temp_override(active_object=meshes[0], selected_objects=meshes, selected_editable_objects=meshes):
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
room = bpy.context.view_layer.objects.active or meshes[0]
room = [o for o in bpy.data.objects if o.type == "MESH"][0]
room.name = "VHRoom"
rep["joined"] = {"objects": len([o for o in bpy.data.objects if o.type == "MESH"]), "tris": tris(room),
                 "materials": len(room.data.materials)}
app = lambda p: (round(VY - p[1], 3), round(VX - p[0], 3))  # source (x,y) -> app (x,z)
rep["app_path"] = [app(p) for p in PATH]

# ------------------------------------------------------------------ 7. export + save
for o in bpy.data.objects:
    o.select_set(o.type == "MESH")
bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format="GLB", use_selection=True, export_yup=True,
                          export_apply=True, export_image_format="JPEG", export_jpeg_quality=88)
rep["glb_bytes"] = os.path.getsize(OUT_GLB)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "vh_built.blend"))

# ------------------------------------------------------------------ 8. Eevee previews from the viewer
try:
    sc.render.engine = "BLENDER_EEVEE"
except TypeError:
    pass
w = bpy.data.worlds.new("W"); sc.world = w
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
bg.inputs["Color"].default_value = (0.80, 0.78, 0.75, 1); bg.inputs["Strength"].default_value = 0.7
sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN")); sc.collection.objects.link(sun)
sun.data.energy = 2.5; sun.rotation_euler = (math.radians(50), math.radians(-25), math.radians(30))
sc.view_settings.view_transform = "AgX"
sc.render.image_settings.file_format = "JPEG"
ez = seat_z + 0.76                     # seated eye height
ex = -(VX - seat_x)                    # seat in the re-centred Blender frame (x = -app z), slightly back
shots = {"pv_sofa": ((0, 0, 1.5), (0, 1.64, 0.75), 18), "pv_wide": ((0, 0, 1.5), (0, 3, 0.9), 12),
         "pv_left": ((0, 0, 1.5), (-3, 0.6, 1.0), 14), "pv_behind": ((0, 0, 1.5), (0, -3, 1.0), 14),
         "pv_seated": ((0, ex, ez), (0, 1.8, 0.75), 16), "pv_chair": ((1.1, 0.9, 1.6), (0, 0.0, 0.35), 18),
         "pv_plan": ((-1.5, 1.8, 9.0), (-1.5, 1.8, 0.0), 22)}
for name, (loc, look, lens) in shots.items():
    cd = bpy.data.cameras.new(name); cd.lens = lens; cd.clip_start = 6.75 if name == "pv_plan" else 0.05
    co = bpy.data.objects.new(name, cd); sc.collection.objects.link(co); co.location = loc
    co.rotation_euler = (Vector(look) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co; sc.render.resolution_x, sc.render.resolution_y = 1280, 800
    sc.render.filepath = os.path.join(OUT, name + ".jpg"); bpy.ops.render.render(write_still=True)
print("@@JSON@@" + json.dumps(rep, default=str))
