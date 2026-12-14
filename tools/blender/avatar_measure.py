"""Measure what the app needs from an exported avatar blend: seat contact height and mouth position
while seated, and standing hip height. Run: blender -b <export.blend> -P avatar_measure.py -- <sit_clip> <frame>"""
import bpy, sys, json
import numpy as np
from mathutils import Vector
args = sys.argv[sys.argv.index("--") + 1:]
clip, fr = args[0], int(args[1])
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
body = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.lower().endswith("body"))
skirt = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig and "suit" in o.name.lower()]
head_name = "head"
PELVIS = "pelvis"
# mouth centre at rest: vertices that move most in jawOpen
kb = body.data.shape_keys.key_blocks
n = len(body.data.vertices)
b0 = np.empty(n * 3, np.float32); kb[0].data.foreach_get("co", b0)
j = np.empty(n * 3, np.float32); kb["jawOpen"].data.foreach_get("co", j)
d = np.linalg.norm((j - b0).reshape(-1, 3), axis=1)
top = np.argsort(d)[-60:]
mouth_rest = Vector(b0.reshape(-1, 3)[top].mean(axis=0))
rig.animation_data.action = None
for pb in rig.pose.bones: pb.matrix_basis.identity()
bpy.context.view_layer.update()
H_rest = rig.data.bones[head_name].matrix_local.copy()
act = bpy.data.actions[clip]
rig.animation_data.action = act
bpy.context.scene.frame_set(int(act.frame_range[0]) + fr)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
H = rig.evaluated_get(dg).pose.bones[head_name].matrix.copy()
mouth_sit = H @ H_rest.inverted() @ mouth_rest
pts = []
for o in [body] + skirt:
    e = o.evaluated_get(dg); me = e.to_mesh()
    a = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", a)
    e.to_mesh_clear()
    a = a.reshape(-1, 3) @ np.array(o.matrix_world.to_3x3()).T + np.array(o.matrix_world.translation)
    pts.append(a)
P = np.concatenate(pts)
pose = rig.evaluated_get(dg).pose.bones
knee_y = min(pose["calf_l"].head.y, pose["calf_r"].head.y)
py = pose[PELVIS].head.y
under = P[(np.abs(P[:, 1] - py) < 0.08) & (np.abs(P[:, 0]) < 0.2) & (P[:, 2] > 0.25)]
out = {"seat_contact_z": round(float(under[:, 2].min()), 3), "knee_y": round(knee_y, 3),
       "mouth_rest": [round(v, 3) for v in mouth_rest], "mouth_sit_blender": [round(v, 3) for v in mouth_sit],
       "mouth_sit_gltf_yup": [round(mouth_sit.x, 3), round(mouth_sit.z, 3), round(-mouth_sit.y, 3)],
       "hip_rest_z": round(rig.data.bones["thigh_l"].head_local.z, 3),
       "back_y": round(float(P[:, 1].max()), 3), "pelvis_sit": [round(v, 3) for v in pose["pelvis"].head]}
print("@@JSON@@" + json.dumps(out))
