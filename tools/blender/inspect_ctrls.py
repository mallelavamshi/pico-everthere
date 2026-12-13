import bpy, json
def run():
    rig = bpy.data.objects["Fem-A_Tia_RIG"]
    names = ["c_traj","c_pos","c_root_master.x","c_root.x","c_spine_01.x","c_spine_02.x","c_spine_03.x","c_neck.x","c_head.x",
             "c_foot_ik.l","c_foot_ik.r","c_foot_01.l","c_leg_pole.l","c_leg_pole.r","c_hand_ik.l","c_hand_ik.r","c_arms_pole.l","c_arms_pole.r",
             "c_shoulder.l","c_arm_fk.l","c_forearm_fk.l","c_hand_fk.l","c_eye_target.x","c_eye_target.l","c_jawbone.x","c_thigh_fk.l"]
    out = {}
    for n in names:
        b = rig.data.bones.get(n); pb = rig.pose.bones.get(n)
        if not b: out[n] = None; continue
        out[n] = {"head": [round(x,3) for x in b.head_local], "tail": [round(x,3) for x in b.tail_local], "parent": b.parent.name if b.parent else None,
                  "rotmode": pb.rotation_mode, "loc": [round(x,3) for x in pb.location], "rq": [round(x,3) for x in pb.rotation_quaternion], "re": [round(x,3) for x in pb.rotation_euler],
                  "cons": [c.type for c in pb.constraints], "x_axis": [round(x,3) for x in b.matrix_local.col[0][:3]], "y_axis": [round(x,3) for x in b.matrix_local.col[1][:3]], "z_axis": [round(x,3) for x in b.matrix_local.col[2][:3]]}
    # deform hierarchy check
    deform = {b.name for b in rig.data.bones if b.use_deform}
    orphan = []
    for b in rig.data.bones:
        if b.use_deform:
            p = b.parent
            while p and p.name not in deform: p = p.parent
            if p is None and b.name != "root.x": orphan.append(b.name)
    out["deform_without_deform_ancestor"] = orphan[:30]
    out["pose_position"] = rig.data.pose_position
    return out
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
