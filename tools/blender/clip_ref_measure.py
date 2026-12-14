"""Measure where an exported avatar's clips put the pelvis/head/feet (reference for retargeting new clips).
Run: blender -b <grandma_export.blend> --python-exit-code 1 -P clip_ref_measure.py
"""
import bpy, json

sc = bpy.context.scene
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
out = {}
for act in bpy.data.actions:
    rig.animation_data.action = act
    f0, f1 = (int(round(v)) for v in act.frame_range)
    rows = []
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        pb = rig.pose.bones
        mw = rig.matrix_world
        rows.append((mw @ pb["pelvis"].head, mw @ pb["head"].head,
                     min((mw @ pb["ball_l"].head).z, (mw @ pb["ball_r"].head).z)))
    r3 = lambda v: [round(x, 3) for x in v]
    mean = lambda vs: sum(vs, rows[0][0] * 0) / len(vs)
    out[act.name] = dict(frames=[f0, f1], pelvis_start=r3(rows[0][0]), pelvis_end=r3(rows[-1][0]),
                         pelvis_mean=r3(mean([r[0] for r in rows])), head_start=r3(rows[0][1]), head_end=r3(rows[-1][1]),
                         ball_z_min=round(min(r[2] for r in rows), 3))
print("@@JSON@@" + json.dumps(out))
