"""Stage 2: author Tia's clips on the Auto-Rig Pro controllers.

Character faces -Y in Blender (becomes +Z / toward the viewer in glTF).
All offsets below are in world metres / degrees, converted to each controller's local space.
Clips: stand_idle, walk (in place; app moves the root), sit_down, sit_idle, sit_talk, stand_up.
"""
import bpy, json, math, sys
from mathutils import Vector, Quaternion, Matrix

IN_BLEND = r"V:\PICO\assets-src\tia\work\tia_stage1.blend"
OUT_BLEND = r"V:\PICO\assets-src\tia\work\tia_stage2.blend"
RIG = "Fem-A_Tia_RIG"
FPS = 30
CTRL = ["c_root_master.x", "c_spine_01.x", "c_spine_02.x", "c_spine_03.x", "c_head.x",
        "c_foot_ik.l", "c_foot_ik.r", "c_hand_ik.l", "c_hand_ik.r"]

# ---- tunables -------------------------------------------------------------
SEAT_HIPS = Vector((0.0, 0.235, -0.445))   # hips offset when seated (back, down)
STAND_HIPS = Vector((0.0, 0.0, -0.012))
HAND_STAND = Vector((0.205, -0.005, 0.955))  # left hand target (world) standing
HAND_SEAT = Vector((0.145, -0.075, 0.655))   # left hand resting on thigh
WALK_N = 32                 # frames per walk cycle (2 steps)
WALK_A = 0.21               # half step length (m)
WALK_STANCE = 0.6
LOOK_UP_SEATED = 6.0        # deg head pitch up when seated (toward a standing viewer)
# ---------------------------------------------------------------------------

rig = None
REST = {}

def axis_q(axis, deg):
    v = {"X": Vector((1, 0, 0)), "Y": Vector((0, 1, 0)), "Z": Vector((0, 0, 1))}[axis]
    return Quaternion(v, math.radians(deg))

def world_q(rots):
    q = Quaternion()
    for ax, d in rots:
        q = axis_q(ax, d) @ q
    return q

def to_local_q(name, qw):
    r = REST[name]["rq"]
    return r.inverted() @ qw @ r

def to_local_v(name, vw):
    return REST[name]["rm"].inverted() @ vw

def hand_entry(side, target, twist=0.0, extra=None):
    """IK hand: move to target (given for the left side; mirrored for right) and orient
    the hand so it follows the shoulder->hand direction."""
    name = "c_hand_ik." + side
    t = target.copy()
    if side == "r":
        t.x = -t.x
    rest_head = REST[name]["head"]
    sh = REST["c_arm_fk." + side]["head"]
    rest_dir = (rest_head - sh).normalized()
    new_dir = (t - sh).normalized()
    q = rest_dir.rotation_difference(new_dir)
    tw = Quaternion(new_dir, math.radians(twist if side == "l" else -twist))
    q = tw @ q
    if extra:
        e = world_q(extra if side == "l" else [(a, d if a == "X" else -d) for a, d in extra])
        q = e @ q
    return {"loc": t - rest_head, "rotq": q}

def apply(pose):
    for n in CTRL:
        pb = rig.pose.bones[n]
        pb.rotation_mode = "QUATERNION"
        pb.location = (0, 0, 0)
        pb.rotation_quaternion = (1, 0, 0, 0)
    for n, e in pose.items():
        pb = rig.pose.bones[n]
        if "loc" in e:
            pb.location = to_local_v(n, Vector(e["loc"]))
        q = Quaternion()
        if "rot" in e:
            q = world_q(e["rot"])
        if "rotq" in e:
            q = e["rotq"] @ q
        pb.rotation_quaternion = to_local_q(n, q)

def key(frame):
    for n in CTRL:
        pb = rig.pose.bones[n]
        pb.keyframe_insert("location", frame=frame, group=n)
        pb.keyframe_insert("rotation_quaternion", frame=frame, group=n)

def new_action(name):
    act = bpy.data.actions.get(name)
    if act:
        bpy.data.actions.remove(act)
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    rig.animation_data.action = act
    return act

def lerp(a, b, t):
    return a + (b - a) * t

def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

# ---------------------------------------------------------------- poses
def stand_pose(breath=0.0, sway=0.0):
    hip = STAND_HIPS + Vector((sway * 0.006, 0, 0.002 * breath))
    return {
        "c_root_master.x": {"loc": hip, "rot": [("Z", sway * 1.5)]},
        "c_spine_02.x": {"rot": [("X", -0.8 * breath)]},
        "c_spine_03.x": {"rot": [("X", -0.6 * breath)]},
        "c_hand_ik.l": hand_entry("l", HAND_STAND + Vector((0, 0, 0.004 * breath)), twist=-20),
        "c_hand_ik.r": hand_entry("r", HAND_STAND + Vector((0, 0, 0.004 * breath)), twist=-20),
    }

def seat_pose(breath=0.0, head_yaw=0.0, head_pitch=0.0, lean=0.0, rhand=None, lhand=None):
    hip = SEAT_HIPS + Vector((0, 0, 0.002 * breath))
    p = {
        "c_root_master.x": {"loc": hip, "rot": [("X", -2.0)]},     # pelvis tilted back a little
        "c_spine_01.x": {"rot": [("X", 6.0 + lean)]},
        "c_foot_ik.l": {"loc": Vector((-0.04, -0.02, 0))},       # knees together
        "c_foot_ik.r": {"loc": Vector((0.04, -0.02, 0))},
        "c_spine_02.x": {"rot": [("X", 1.0 - 0.8 * breath + lean * 0.5)]},
        "c_spine_03.x": {"rot": [("X", -0.6 * breath)]},
        "c_head.x": {"rot": [("X", -LOOK_UP_SEATED + head_pitch), ("Z", head_yaw)]},
        "c_hand_ik.l": lhand or hand_entry("l", HAND_SEAT, twist=-70, extra=[("X", 25)]),
        "c_hand_ik.r": rhand or hand_entry("r", HAND_SEAT, twist=-70, extra=[("X", 25)]),
    }
    return p

# ---------------------------------------------------------------- walk
def foot_track(p):
    """returns (forward, up, pitch_deg) for a foot at phase p (0 = heel strike)."""
    p %= 1.0
    toe_len = 0.12
    if p < WALK_STANCE:
        s = p / WALK_STANCE
        fwd = WALK_A - 2 * WALK_A * s
        pitch = 0.0
        if s < 0.12:
            pitch = lerp(12.0, 0.0, s / 0.12)
        elif s > 0.7:
            pitch = lerp(0.0, -28.0, smooth((s - 0.7) / 0.3))
        up = 0.0
    else:
        s = (p - WALK_STANCE) / (1 - WALK_STANCE)
        fwd = -WALK_A + 2 * WALK_A * smooth(s)
        up = 0.085 * math.sin(math.pi * s)
        pitch = lerp(-28.0, 12.0, smooth(s * 1.15))
    if pitch < 0:   # heel lift pivots about the toe ball
        th = math.radians(-pitch)
        up += toe_len * math.sin(th)
        fwd -= toe_len * (1 - math.cos(th))
    return fwd, up, pitch

def walk_pose(p):
    pose = {}
    for side, off in (("l", 0.0), ("r", 0.5)):
        fwd, up, pitch = foot_track(p + off)
        # forward is -Y in world
        pose["c_foot_ik." + side] = {"loc": Vector((0, -fwd, up)), "rot": [("X", pitch)]}
    tp = 2 * math.pi * p
    hip_z = -0.045 - 0.014 * math.cos(2 * tp - 0.35)
    hip_x = 0.012 * math.cos(tp - 0.3 * 2 * math.pi)
    pose["c_root_master.x"] = {"loc": Vector((hip_x, 0, hip_z)), "rot": [("X", 4.0), ("Z", -5.0 * math.cos(tp))]}
    pose["c_spine_02.x"] = {"rot": [("Z", 4.0 * math.cos(tp))]}
    pose["c_spine_03.x"] = {"rot": [("Z", 2.5 * math.cos(tp)), ("X", -2.0)]}
    pose["c_head.x"] = {"rot": [("X", -2.0)]}
    for side, sgn in (("l", -1.0), ("r", 1.0)):
        swing = sgn * math.cos(tp)            # left arm back when left foot forward
        tgt = HAND_STAND + Vector((0.0, -0.11 * swing, 0.025 * max(0.0, swing) + hip_z * 0.8))
        pose["c_hand_ik." + side] = hand_entry(side, tgt, twist=-20, extra=[("X", 14 * swing)])
    return pose

# ---------------------------------------------------------------- clips
def clip_stand_idle():
    new_action("stand_idle")
    n = 90
    for f in range(0, n + 1, 3):
        t = f / n
        apply(stand_pose(breath=math.sin(2 * math.pi * t), sway=math.sin(2 * math.pi * t + 0.7)))
        key(f)
    return n

def clip_walk():
    new_action("walk")
    for f in range(0, WALK_N + 1):
        apply(walk_pose(f / WALK_N))
        key(f)
    return WALK_N

def clip_sit_down():
    new_action("sit_down")
    s0 = stand_pose()
    apply(s0); key(0)
    mid1 = stand_pose()
    mid1["c_root_master.x"] = {"loc": STAND_HIPS + Vector((0, 0.05, -0.10)), "rot": [("X", 6)]}
    mid1["c_spine_01.x"] = {"rot": [("X", 14)]}
    mid1["c_spine_02.x"] = {"rot": [("X", 6)]}
    mid1["c_head.x"] = {"rot": [("X", 6)]}
    mid1["c_hand_ik.l"] = hand_entry("l", HAND_STAND + Vector((0.0, -0.10, -0.06)), twist=-35)
    mid1["c_hand_ik.r"] = hand_entry("r", HAND_STAND + Vector((0.0, -0.10, -0.06)), twist=-35)
    apply(mid1); key(14)
    mid2 = seat_pose(lean=12)
    mid2["c_root_master.x"] = {"loc": SEAT_HIPS + Vector((0, -0.04, 0.10)), "rot": [("X", 2)]}
    mid2["c_spine_01.x"] = {"rot": [("X", 20)]}
    mid2["c_head.x"] = {"rot": [("X", 4)]}
    apply(mid2); key(30)
    apply(seat_pose()); key(46)
    return 46

def clip_stand_up():
    new_action("stand_up")
    apply(seat_pose()); key(0)
    a = seat_pose(lean=14)
    a["c_spine_01.x"] = {"rot": [("X", 24)]}
    a["c_head.x"] = {"rot": [("X", 4)]}
    apply(a); key(12)
    b = stand_pose()
    b["c_root_master.x"] = {"loc": STAND_HIPS + Vector((0, 0.07, -0.16)), "rot": [("X", 8)]}
    b["c_spine_01.x"] = {"rot": [("X", 18)]}
    b["c_head.x"] = {"rot": [("X", 6)]}
    apply(b); key(26)
    apply(stand_pose()); key(42)
    return 42

def clip_sit_idle():
    new_action("sit_idle")
    n = 120
    for f in range(0, n + 1, 3):
        t = f / n
        apply(seat_pose(breath=math.sin(4 * math.pi * t),
                        head_yaw=3.0 * math.sin(2 * math.pi * t),
                        head_pitch=1.5 * math.sin(4 * math.pi * t + 1.0)))
        key(f)
    return n

def clip_sit_talk():
    new_action("sit_talk")
    n = 120
    for f in range(0, n + 1, 2):
        t = f / n
        # right-hand gesture: rises from the thigh, small beat, returns
        g = smooth((t - 0.10) / 0.18) * (1 - smooth((t - 0.72) / 0.18))
        beat = 0.025 * math.sin(2 * math.pi * 3 * t) * g
        rtgt = HAND_SEAT.lerp(Vector((0.17, -0.27, 0.80)), g) + Vector((0, 0, beat))
        rh = hand_entry("r", rtgt, twist=lerp(-70, -10, g), extra=[("X", lerp(25, -20, g))])
        apply(seat_pose(breath=math.sin(4 * math.pi * t),
                        head_yaw=4.0 * math.sin(2 * math.pi * t + 0.4),
                        head_pitch=3.0 * math.sin(2 * math.pi * 2 * t) * (0.5 + 0.5 * g),
                        lean=3.0 * g, rhand=rh))
        key(f)
    return n

def run():
    global rig
    bpy.context.scene.render.fps = FPS
    rig = bpy.data.objects[RIG]
    rig.animation_data_create()
    for n in CTRL + ["c_arm_fk.l", "c_arm_fk.r"]:
        b = rig.data.bones[n]
        REST[n] = {"rm": b.matrix_local.to_3x3(), "rq": b.matrix_local.to_quaternion(), "head": b.head_local.copy()}
    # remove pose-library actions so only our clips remain
    keep = set()
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    lengths = {}
    lengths["stand_idle"] = clip_stand_idle()
    lengths["walk"] = clip_walk()
    lengths["sit_down"] = clip_sit_down()
    lengths["sit_idle"] = clip_sit_idle()
    lengths["sit_talk"] = clip_sit_talk()
    lengths["stand_up"] = clip_stand_up()
    rig.animation_data.action = None
    bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND, compress=False)
    return {"clips": lengths, "fps": FPS, "saved": OUT_BLEND}

if __name__ == "__main__":
    bpy.ops.wm.open_mainfile(filepath=IN_BLEND)
    print("@@JSON@@" + json.dumps(run(), default=str))
