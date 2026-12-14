"""Replace grandma's clips with ones retargeted from Mixamo FBX files, then export the GLB.

Works on the .blend saved by grandma_export.py (meshes, face shapes and materials already done), so the
clips can be redone without rebuilding her body.

Run: blender -b <grandma_export.blend> --python-exit-code 1 -P grandma_reclip.py -- <mixamo_dir> <out.glb> [<save.blend>]
"""
import bpy, sys, os, json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avatar_clips

args = sys.argv[sys.argv.index("--") + 1:]
MIXAMO_DIR, OUT_GLB = args[0], args[1]
SAVE = args[2] if len(args) > 2 else None
os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)

log = {}
rig = next(o for o in bpy.data.objects if o.type == "ARMATURE")
if rig.animation_data:
    rig.animation_data.action = None
for a in list(bpy.data.actions):
    bpy.data.actions.remove(a)
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"
    pb.location = (0, 0, 0); pb.rotation_quaternion = (1, 0, 0, 0); pb.scale = (1, 1, 1)
bpy.context.view_layer.update()

avatar_clips.build(rig, MIXAMO_DIR, log)
if SAVE:
    bpy.ops.wm.save_as_mainfile(filepath=SAVE)
avatar_clips.export_glb(rig, OUT_GLB, log)
print("@@JSON@@" + json.dumps(log, default=str))
