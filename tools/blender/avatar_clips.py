"""Grandma's clips, retargeted from Mixamo FBX files (X Bot skeleton) onto her MPFB game_engine skeleton.

Used by grandma_export.py (full build) and grandma_reclip.py (clips only, on the saved export .blend).

Clips the app plays (LivingRoomDirector): stand_idle, walk, sit_down, sit_idle, sit_talk, stand_up.
- Rotations transfer as world-space deltas from each skeleton's rest pose; her arms and legs are first
  turned to the source's rest directions so she inherits its stance instead of her A-pose splay.
- Hip translation scales by hip-joint height (her legs are shorter than X Bot's).
- Seated clips share one seat: each is moved so its seated pelvis lands on the same point and height,
  and the legs are re-solved (two-bone IK) so the feet sit where the source's feet are, scaled.
- walk: Mixamo's root motion is removed (the app moves her), then the stride is shortened and slowed
  (an older woman's gait) and the hips re-grounded each frame.
- stand_idle: none was downloaded, so it is made from the first (standing) frame of sit_down with
  breathing, a slow weight shift and small head movement, feet held in place.
"""
import bpy, os, math
from mathutils import Matrix, Vector, Quaternion

FPS = 30
# clip -> (file, options). seat: which frames are fully seated (end / start / mean).
CLIP_SRC = {
    "sit_down": ("Stand To Sit.fbx", {"seat": "end"}),
    "stand_up": ("Sit To Stand.fbx", {"seat": "start"}),
    "sit_idle": ("Sitting Idle.fbx", {"seat": "mean", "loop": 12}),
    "sit_talk": ("Sitting Talking (1).fbx", {"seat": "mean", "loop": 24,
                                             "frames": int(os.environ.get("GM_TALK_FRAMES", "451"))}),
    "walk": ("Walking.fbx", {"walk": True}),
}
# seated pelvis height (m) on the 0.40 m sofa; tuned with avatar_measure.py (seat contact ~0.36)
SEAT_PELVIS_Z = float(os.environ.get("GM_SEAT_PELVIS_Z", "0.527"))
WALK_AMP = float(os.environ.get("GM_WALK_AMP", "0.72"))     # stride amplitude kept
WALK_RATE = float(os.environ.get("GM_WALK_RATE", "0.8"))    # playback rate kept
IDLE_SECONDS = 8


def mixamo_map():
    m = {"pelvis": "Hips", "spine_01": "Spine", "spine_02": "Spine1", "spine_03": "Spine2",
         "neck_01": "Neck", "head": "Head"}
    for s, S in (("l", "Left"), ("r", "Right")):
        m.update({f"clavicle_{s}": f"{S}Shoulder", f"upperarm_{s}": f"{S}Arm", f"lowerarm_{s}": f"{S}ForeArm",
                  f"hand_{s}": f"{S}Hand", f"thigh_{s}": f"{S}UpLeg", f"calf_{s}": f"{S}Leg",
                  f"foot_{s}": f"{S}Foot", f"ball_{s}": f"{S}ToeBase"})
        for fg, F in (("thumb", "Thumb"), ("index", "Index"), ("middle", "Middle"), ("ring", "Ring"), ("pinky", "Pinky")):
            for i in (1, 2, 3):
                m[f"{fg}_0{i}_{s}"] = f"{S}Hand{F}{i}"
    return m


MAP = mixamo_map()
# bones turned to the source's rest direction: target -> (target child, source bone, source child)
ALIGN = {}
for _s, _S in (("l", "Left"), ("r", "Right")):
    ALIGN[f"upperarm_{_s}"] = (f"lowerarm_{_s}", f"{_S}Arm", f"{_S}ForeArm")
    ALIGN[f"lowerarm_{_s}"] = (f"hand_{_s}", f"{_S}ForeArm", f"{_S}Hand")
    ALIGN[f"hand_{_s}"] = (f"middle_01_{_s}", f"{_S}Hand", f"{_S}HandMiddle1")
    ALIGN[f"thigh_{_s}"] = (f"calf_{_s}", f"{_S}UpLeg", f"{_S}Leg")
    ALIGN[f"calf_{_s}"] = (f"foot_{_s}", f"{_S}Leg", f"{_S}Foot")
    ALIGN[f"foot_{_s}"] = (f"ball_{_s}", f"{_S}Foot", f"{_S}ToeBase")


class Target:
    """Rest data of the target rig (armature space == world: the rig sits at the origin)."""

    def __init__(self, rig):
        self.rig = rig
        self.order = []

        def rec(b):
            self.order.append(b.name)
            for c in b.children:
                rec(c)
        for b in rig.data.bones:
            if b.parent is None:
                rec(b)
        self.parent = {b.name: (b.parent.name if b.parent else None) for b in rig.data.bones}
        self.T_rest = {n: rig.data.bones[n].matrix_local.copy() for n in self.order}
        self.local_rest = {n: (self.T_rest[self.parent[n]].inverted() @ self.T_rest[n]) if self.parent[n] else self.T_rest[n]
                           for n in self.order}
        self.local_rest_inv = {n: m.inverted() for n, m in self.local_rest.items()}
        missing = [n for n in MAP if n not in self.T_rest]
        if missing:
            raise RuntimeError(f"target rig lacks bones {missing}")
        self.k_hip = None

    def fk(self, B):
        W = {}
        for n in self.order:
            p = self.parent[n]
            W[n] = (W[p] @ self.local_rest[n] @ B[n]) if p else (self.local_rest[n] @ B[n])
        return W

    def basis(self, W):
        out = {}
        for n in self.order:
            p = self.parent[n]
            lp = (W[p].inverted() @ W[n]) if p else W[n]
            out[n] = self.local_rest_inv[n] @ lp
        return out

    def move_body(self, W, M):
        """Apply world transform M to every bone below the root (the whole character)."""
        for n in self.order:
            if self.parent[n] is not None:
                W[n] = M @ W[n]


class Source:
    """One imported Mixamo FBX: rest pose and per-frame world matrices of the mapped bones."""

    def __init__(self, path, first=None, count=None):
        sc = bpy.context.scene
        before_o, before_a = set(bpy.data.objects), set(bpy.data.actions)
        before_m, before_i = set(bpy.data.materials), set(bpy.data.images)
        res = bpy.ops.import_scene.fbx(filepath=path)
        if "FINISHED" not in res:
            raise RuntimeError(f"FBX import failed: {path}")
        new = [o for o in bpy.data.objects if o not in before_o]
        arm = next(o for o in new if o.type == "ARMATURE")
        self.pre = next(b.name for b in arm.data.bones if b.name.endswith("Hips"))[:-4]
        names = set(MAP.values())
        MW = arm.matrix_world.copy()
        self.rest = {n: MW @ arm.data.bones[self.pre + n].matrix_local for n in names}
        act = arm.animation_data.action
        f0, f1 = (int(round(v)) for v in act.frame_range)
        if first is not None:
            f0 = max(f0, first)
        if count is not None:
            f1 = min(f1, f0 + count - 1)
        self.frames = list(range(f0, f1 + 1))
        dg = bpy.context.evaluated_depsgraph_get()
        self.P = []
        for f in self.frames:
            sc.frame_set(f)
            ev = arm.evaluated_get(dg)
            self.P.append({n: MW @ ev.pose.bones[self.pre + n].matrix for n in names})
        for o in new:
            data = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if data is not None and data.users == 0:
                (bpy.data.armatures if isinstance(data, bpy.types.Armature) else bpy.data.meshes).remove(data)
        for coll, before in ((bpy.data.actions, before_a), (bpy.data.materials, before_m), (bpy.data.images, before_i)):
            for d in [d for d in coll if d not in before]:
                coll.remove(d)
        self.rest_rot_inv = {n: m.to_3x3().normalized().inverted() for n, m in self.rest.items()}


def reference_pose(tg, src):
    """Target rotations posed into the source's rest pose (limbs turned to the source's directions)."""
    T_ref = {}
    for n in tg.order:
        p = tg.parent[n]
        inherited = (T_ref[p] @ tg.local_rest[n].to_3x3().normalized()) if p else tg.T_rest[n].to_3x3().normalized()
        if n in ALIGN:
            tc, sb, sc_ = ALIGN[n]
            d_rest = (tg.T_rest[tc].translation - tg.T_rest[n].translation).normalized()
            d_local = tg.T_rest[n].to_3x3().normalized().inverted() @ d_rest
            now = inherited @ d_local
            want = (src.rest[sc_].translation - src.rest[sb].translation).normalized()
            inherited = now.rotation_difference(want).to_matrix() @ inherited
        T_ref[n] = inherited
    return T_ref


def retarget(tg, src, hips_offset=None):
    """World matrices of every target bone per source frame."""
    T_ref = reference_pose(tg, src)
    k = tg.k_hip
    hips_rest = src.rest["Hips"].translation
    out = []
    for i, P in enumerate(src.P):
        W = {}
        for n in tg.order:
            p = tg.parent[n]
            if n == "pelvis":
                hp = P["Hips"].translation - (hips_offset[i] if hips_offset else Vector())
                pos = tg.T_rest[n].translation + (hp - hips_rest) * k
            elif p:
                pos = (W[p] @ tg.local_rest[n]).translation
            else:
                pos = tg.T_rest[n].translation
            if n in MAP:
                s = MAP[n]
                R = (P[s].to_3x3().normalized() @ src.rest_rot_inv[s]) @ T_ref[n]
            elif p:
                R = W[p].to_3x3().normalized() @ tg.local_rest[n].to_3x3().normalized()
            else:
                R = tg.T_rest[n].to_3x3().normalized()
            W[n] = Matrix.Translation(pos) @ R.to_4x4()
        out.append(W)
    return out


def leg_ik(W, s, foot0, ball0):
    """Re-bend thigh/calf so the foot reaches foot0 (keeping the knee's bend direction); ball follows."""
    th, ca, ft, bl = f"thigh_{s}", f"calf_{s}", f"foot_{s}", f"ball_{s}"
    hip = W[th].translation.copy(); knee = W[ca].translation.copy(); ank = W[ft].translation.copy()
    L1 = (knee - hip).length; L2 = (ank - knee).length
    tgt = foot0.translation
    v = tgt - hip
    d = max(abs(L1 - L2) + 1e-4, min(v.length, L1 + L2 - 1e-4))
    u = v.normalized()
    pole = (knee - hip) - u * (knee - hip).dot(u)
    if pole.length < 1e-6:
        return
    pole.normalize()
    c = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    new_knee = hip + u * (L1 * c) + pole * (L1 * math.sqrt(1 - c * c))
    new_ank = hip + u * d
    R1 = (knee - hip).rotation_difference(new_knee - hip).to_matrix()
    R2 = (ank - knee).rotation_difference(new_ank - new_knee).to_matrix()
    W[th] = Matrix.Translation(hip) @ (R1 @ W[th].to_3x3().normalized()).to_4x4()
    W[ca] = Matrix.Translation(new_knee) @ (R2 @ W[ca].to_3x3().normalized()).to_4x4()
    off = Matrix.Translation(new_ank - tgt)
    W[ft] = off @ foot0
    W[bl] = off @ ball0


def seat(tg, Ws, src, mode, S_xy, log, name):
    """Move the clip so its seated pelvis is at S_xy / SEAT_PELVIS_Z; feet planted throughout."""
    pz = [W["pelvis"].translation for W in Ws]
    if mode == "end":
        seated = pz[-1].copy(); stand_z = pz[0].z
    elif mode == "start":
        seated = pz[0].copy(); stand_z = pz[-1].z
    else:
        seated = sum(pz, Vector()) / len(pz); stand_z = tg.T_rest["pelvis"].translation.z
    if S_xy is None:
        S_xy = Vector((seated.x, seated.y))
    shift = Vector((S_xy.x - seated.x, S_xy.y - seated.y, 0.0))
    lift = SEAT_PELVIS_Z - seated.z
    for W, P in zip(Ws, src.P):
        kk = (stand_z - W["pelvis"].translation.z) / max(stand_z - seated.z, 1e-3)
        kk = max(0.0, min(1.0, kk))
        ref = W["pelvis"].translation + shift          # feet follow the source relative to the un-lifted hips
        tg.move_body(W, Matrix.Translation(shift + Vector((0, 0, lift * kk))))
        plant_feet_at(tg, W, P, src, ref)
    log[name] = {"seated_src_pelvis": [round(v, 3) for v in seated], "shift_xy": [round(shift.x, 3), round(shift.y, 3)],
                 "lift": round(lift, 3)}
    return S_xy


def plant_feet_at(tg, W, P, src, pel):
    """plant_feet with an explicit reference hip position (feet targets ignore the seat lift)."""
    k = tg.k_hip
    for s, S in (("l", "Left"), ("r", "Right")):
        ft, bl = f"foot_{s}", f"ball_{s}"
        toe = P[f"{S}ToeBase"].translation
        rel = (toe - P["Hips"].translation) * k
        tgt = Vector((pel.x + rel.x, pel.y + rel.y,
                      tg.T_rest[bl].translation.z + (toe.z - src.rest[f"{S}ToeBase"].translation.z) * k))
        ball_from_foot = W[ft].inverted() @ W[bl]
        ankle = tgt - (W[bl].translation - W[ft].translation)
        foot0 = Matrix.Translation(ankle) @ W[ft].to_3x3().normalized().to_4x4()
        leg_ik(W, s, foot0, foot0 @ ball_from_foot)


def to_quats(tg, Bs):
    """Per-bone quaternion lists (sign-continuous) and pelvis locations from basis matrices."""
    rot = {n: [] for n in tg.order}
    loc = []
    for B in Bs:
        for n in tg.order:
            l, q, _ = B[n].decompose()
            prev = rot[n][-1] if rot[n] else None
            if prev is not None and prev.dot(q) < 0:
                q = -q
            rot[n].append(q)
            if n == "pelvis":
                loc.append(l)
    return rot, loc


def from_quats(tg, rot, loc):
    out = []
    for i in range(len(loc)):
        B = {}
        for n in tg.order:
            M = rot[n][i].to_matrix().to_4x4()
            if n == "pelvis":
                M = Matrix.Translation(loc[i]) @ M
            B[n] = M
        out.append(B)
    return out


def close_loop(tg, rot, loc, blend):
    """Blend the last frames toward the first so the clip loops without a pop."""
    N = len(loc)
    blend = min(blend, N - 1)
    for j in range(blend):
        i = N - blend + j
        w = (j + 1) / blend
        w = w * w * (3 - 2 * w)
        for n in tg.order:
            q0 = rot[n][0] if rot[n][0].dot(rot[n][i]) >= 0 else -rot[n][0]
            rot[n][i] = rot[n][i].slerp(q0, w)
        loc[i] = loc[i].lerp(loc[0], w)


def contact(tg, W):
    """How far the lower foot is above its rest (standing) height: 0 = on the floor."""
    c = []
    for s in ("l", "r"):
        c.append(W[f"ball_{s}"].translation.z - tg.T_rest[f"ball_{s}"].translation.z)
        c.append(W[f"foot_{s}"].translation.z - tg.T_rest[f"foot_{s}"].translation.z)
    return min(c)


def process_walk(tg, Ws, log):
    """Shorter, slower stride; hips re-grounded so the lower foot stays on the floor."""
    Bs = [tg.basis(W) for W in Ws]
    rot, loc = to_quats(tg, Bs)
    N = len(loc)
    mean_q = {}
    for n in tg.order:
        acc = [0.0, 0.0, 0.0, 0.0]
        for q in rot[n]:
            acc = [a + c for a, c in zip(acc, (q.w, q.x, q.y, q.z))]
        m = math.sqrt(sum(a * a for a in acc))
        mean_q[n] = Quaternion([a / m for a in acc])
    mean_l = sum(loc, Vector()) / N
    rot = {n: [mean_q[n].slerp(q, WALK_AMP) for q in rot[n]] for n in tg.order}
    loc = [mean_l + (l - mean_l) * WALK_AMP for l in loc]
    # time stretch: the cycle's last frame repeats its first, keep that
    n_new = int(round((N - 1) / WALK_RATE)) + 1
    r2 = {n: [] for n in tg.order}
    l2 = []
    for i in range(n_new):
        s = i * (N - 1) / (n_new - 1)
        j = min(int(s), N - 2)
        t = s - j
        for n in tg.order:
            r2[n].append(rot[n][j].slerp(rot[n][j + 1], t))
        l2.append(loc[j].lerp(loc[j + 1], t))
    out = []
    for B in from_quats(tg, r2, l2):
        W = tg.fk(B)
        tg.move_body(W, Matrix.Translation((0, 0, -contact(tg, W))))
        out.append(W)
    # the speed at which the planted foot slides back = how fast the app must move her
    vs = []
    for a, b in zip(out[:-1], out[1:]):
        s = min(("l", "r"), key=lambda s: min(a[f"ball_{s}"].translation.z, a[f"foot_{s}"].translation.z))
        vs.append((b[f"ball_{s}"].translation.y - a[f"ball_{s}"].translation.y) * FPS)
    log["walk"] = {"frames": n_new, "amp": WALK_AMP, "rate": WALK_RATE,
                   "speed_mps": round(sum(vs) / len(vs), 3), "cycle_s": round((n_new - 1) / FPS, 3)}
    return out


def synth_idle(tg, W0):
    """IDLE_SECONDS loop from one standing pose: breathing, slow weight shift, small head moves, feet fixed."""
    rel = {n: (W0[tg.parent[n]].inverted() @ W0[n]) if tg.parent[n] else W0[n] for n in tg.order}
    n_frames = IDLE_SECONDS * FPS + 1
    out = []
    X, Z = Vector((1, 0, 0)), Vector((0, 0, 1))
    for i in range(n_frames):
        t = i / FPS
        br = math.sin(2 * math.pi * t / 4.0)                 # one breath every 4 s
        sway = math.sin(2 * math.pi * t / IDLE_SECONDS)       # weight shift once per loop
        look = math.sin(2 * math.pi * t / IDLE_SECONDS + 1.3)
        deltas = {
            "spine_02": Matrix.Rotation(math.radians(-0.5 * br), 3, X),
            "spine_03": Matrix.Rotation(math.radians(-0.7 * br), 3, X),
            "neck_01": Matrix.Rotation(math.radians(0.4 * br), 3, X),
            "head": Matrix.Rotation(math.radians(2.5 * look), 3, Z) @ Matrix.Rotation(math.radians(1.0 * math.sin(2 * math.pi * t / 4.0 + 1.0)), 3, X),
        }
        W = {}
        for n in tg.order:
            p = tg.parent[n]
            W[n] = (W[p] @ rel[n]) if p else rel[n].copy()
            if n == "pelvis":
                W[n] = Matrix.Translation((0.007 * sway, 0, 0.002 * br)) @ W[n]
            if n in deltas:
                h = W[n].translation.copy()
                W[n] = Matrix.Translation(h) @ deltas[n].to_4x4() @ Matrix.Translation(-h) @ W[n]
        for s in ("l", "r"):
            leg_ik(W, s, W0[f"foot_{s}"].copy(), W0[f"ball_{s}"].copy())
        out.append(W)
    return out


def write_action(tg, name, Ws):
    rot, loc = to_quats(tg, [tg.basis(W) for W in Ws])
    return _write(tg, name, rot, loc)


def _write(tg, name, rot, loc):
    rig = tg.rig
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    rig.animation_data_create()
    rig.animation_data.action = act
    N = len(loc)
    for n in tg.order:
        chans = [("rotation_quaternion", rot[n], 4)]
        if n == "pelvis":
            chans.append(("location", loc, 3))
        for path, vals, size in chans:
            for i in range(size):
                fc = act.fcurve_ensure_for_datablock(rig, f'pose.bones["{n}"].{path}', index=i, group_name=n)
                fc.keyframe_points.add(N)
                co = []
                for f, v in enumerate(vals):
                    co += [float(f), float(v[i])]
                fc.keyframe_points.foreach_set("co", co)
                fc.update()
    rig.animation_data.action = None
    return N


def build(rig, mixamo_dir, log):
    """Create the six actions on rig from the Mixamo files in mixamo_dir. Fills log['clips'] etc."""
    sc = bpy.context.scene
    sc.render.fps, sc.render.fps_base = FPS, 1.0
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
    tg = Target(rig)
    hidden = []
    for o in bpy.data.objects:
        if o.type == "MESH" and not o.hide_viewport:
            o.hide_viewport = True; hidden.append(o)    # skip evaluating her meshes while sampling
    made, seat_log = {}, {}
    try:
        def load(clip):
            fn, opt = CLIP_SRC[clip]
            return Source(os.path.join(mixamo_dir, fn), count=opt.get("frames")), opt

        src, opt = load("sit_down")
        tg.k_hip = tg.T_rest["thigh_l"].translation.z / src.rest["LeftUpLeg"].translation.z
        log["hip_scale"] = round(tg.k_hip, 3)
        Ws = retarget(tg, src)
        S_xy = seat(tg, Ws, src, "end", None, seat_log, "sit_down")
        made["sit_down"] = write_action(tg, "sit_down", Ws)
        stand0 = {n: m.copy() for n, m in Ws[0].items()}
        log["stand_pelvis"] = [round(v, 3) for v in stand0["pelvis"].translation]
        log["seat_pelvis"] = [round(S_xy.x, 3), round(S_xy.y, 3), SEAT_PELVIS_Z]
        log["sit_back"] = round(S_xy.y, 3)

        for clip in ("stand_up", "sit_idle", "sit_talk"):
            src, opt = load(clip)
            Ws = retarget(tg, src)
            seat(tg, Ws, src, opt["seat"], S_xy, seat_log, clip)
            if opt.get("loop"):
                rot, loc = to_quats(tg, [tg.basis(W) for W in Ws])
                close_loop(tg, rot, loc, opt["loop"])
                made[clip] = _write(tg, clip, rot, loc)
            else:
                made[clip] = write_action(tg, clip, Ws)

        src, opt = load("walk")
        h = [P["Hips"].translation for P in src.P]
        n = len(h) - 1
        drift = [Vector(((h[-1].x - h[0].x) * i / n, (h[-1].y - h[0].y) * i / n, 0)) for i in range(len(h))]
        log["walk_src_root_motion_m"] = round((h[-1] - h[0]).length, 3)
        Ws = retarget(tg, src, hips_offset=drift)
        made["walk"] = write_action(tg, "walk", process_walk(tg, Ws, log))

        made["stand_idle"] = write_action(tg, "stand_idle", synth_idle(tg, stand0))
    finally:
        for o in hidden:
            o.hide_viewport = False
    log["clips"] = made
    log["seat"] = seat_log
    # measurements (rig at origin)
    for clip, f in (("sit_idle", 20), ("stand_idle", 0)):
        rig.animation_data.action = bpy.data.actions[clip]
        sc.frame_set(f)
        bpy.context.view_layer.update()
        pb = rig.pose.bones
        log[f"{clip}_pelvis"] = [round(v, 3) for v in pb["pelvis"].head]
        log[f"{clip}_head"] = [round(v, 3) for v in pb["head"].head]
    rig.animation_data.action = bpy.data.actions["stand_idle"]
    sc.frame_set(0)
    return tg


EXPORT_OPTS = dict(export_format="GLB", use_selection=True, export_apply=False, export_yup=True,
                   export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True, export_frame_step=1,
                   export_anim_slide_to_zero=True, export_optimize_animation_size=True, export_reset_pose_bones=True,
                   export_skins=True, export_all_influences=False, export_def_bones=False,
                   export_morph=True, export_morph_normal=False, export_morph_tangent=False, export_morph_animation=False,
                   export_image_format="AUTO", export_texcoords=True, export_normals=True, export_tangents=False,
                   export_materials="EXPORT", export_cameras=False, export_lights=False, export_extras=False,
                   export_bake_animation=False, export_anim_single_armature=True)


# Bones the app poses itself every frame (her neck and head turn to look at the viewer). Their channels are
# removed from every clip after export, so a playing clip never overwrites the app's pose.
CODE_DRIVEN_BONES = [b for b in os.environ.get("GM_CODE_BONES", "neck_01,head").split(",") if b]


def export_glb(rig, out_glb, log):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    objs = [rig] + [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig]
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = rig
    props = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    kw = {k: v for k, v in EXPORT_OPTS.items() if k in props}
    kw["filepath"] = out_glb
    log["export_dropped_options"] = [k for k in EXPORT_OPTS if k not in props]
    log["export_result"] = list(bpy.ops.export_scene.gltf(**kw))
    if CODE_DRIVEN_BONES:
        import sys
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import glb_strip_channels
        log["stripped_channels"] = glb_strip_channels.strip(out_glb, out_glb, CODE_DRIVEN_BONES)
    log["glb_bytes"] = os.path.getsize(out_glb)
    log["meshes"] = {o.name: sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs if o.type == "MESH"}
    log["tris"] = sum(log["meshes"].values())
