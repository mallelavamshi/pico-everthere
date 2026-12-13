import bpy, json
def fc_paths(act):
    paths = []
    try:
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    paths += [f.data_path for f in cb.fcurves]
    except Exception as e:
        paths.append("ERR " + str(e))
    if not paths and hasattr(act, "fcurves"):
        paths = [f.data_path for f in act.fcurves]
    return paths
def run():
    out = {}
    body = bpy.data.objects["Fem-A2__Whl_BY_Tia.Blender"]
    head = bpy.data.objects["Fem-A__Head_C_Teeth_Bottom"]
    out["body_sk"] = [k.name for k in body.data.shape_keys.key_blocks]
    out["teeth_sk"] = [k.name for k in head.data.shape_keys.key_blocks]
    # drivers on shape keys
    sk = body.data.shape_keys
    out["body_sk_drivers"] = [(d.data_path, [v.targets[0].bone_target if v.targets else None for v in d.driver.variables], d.driver.expression) for d in (sk.animation_data.drivers if sk.animation_data else [])][:40]
    out["body_sk_driver_count"] = len(sk.animation_data.drivers) if sk.animation_data else 0
    for a in ["Vis.10.aa-ah", "Vis.0.Sil", "Eye.close.down", "Ps004.sit", "Ps014.sit", "Mth.Sml.Cls.1", "_Pose.DEFAULT"]:
        act = bpy.data.actions.get(a)
        p = fc_paths(act) if act else None
        out["act_" + a] = {"n": len(p) if p else 0, "sample": sorted(set(p))[:60] if p else None, "range": tuple(act.frame_range) if act else None}
    rig = bpy.data.objects["Fem-A_Tia_RIG"]
    out["rig_deform"] = [b.name for b in rig.data.bones if b.use_deform]
    pr = bpy.data.objects["Ponytail_rig"]
    out["ponytail_rig"] = {"parent": pr.parent.name if pr.parent else None, "parent_bone": pr.parent_bone, "parent_type": pr.parent_type,
        "constraints": [(c.type, getattr(c, "target", None) and c.target.name, getattr(c, "subtarget", None)) for c in pr.constraints],
        "bone_constraints": [(pb.name, [(c.type, getattr(c, "subtarget", None)) for c in pb.constraints]) for pb in pr.pose.bones if pb.constraints][:10]}
    out["rig_anim"] = rig.animation_data.action.name if rig.animation_data and rig.animation_data.action else None
    out["rig_matrix"] = [list(r) for r in rig.matrix_world]
    out["rig_dims"] = list(rig.dimensions)
    out["body_dims"] = list(body.dimensions)
    out["pose_lib_assets"] = [a.name for a in bpy.data.actions if a.asset_data][:5]
    return out
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
