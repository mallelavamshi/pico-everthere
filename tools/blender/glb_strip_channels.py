"""Remove the animation channels that target some nodes (bones) from a GLB.

The app drives those bones itself (grandma's neck and head look at the viewer), so the clips must not
key them: a playing clip would overwrite the app's pose every frame. Plain Python (no bpy), so it runs
from avatar_clips.export_glb inside Blender or on its own:

    python glb_strip_channels.py in.glb out.glb neck_01 head

Only the JSON chunk changes: the dropped samplers' accessors stay in the binary chunk (a few KB).
"""
import json
import struct
import sys


def strip(src, dst, names):
    data = open(src, "rb").read()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{src}: not a glTF 2 binary")
    jlen, jtype = struct.unpack_from("<II", data, 12)
    if jtype != 0x4E4F534A:
        raise ValueError(f"{src}: first chunk is not JSON")
    doc = json.loads(data[20:20 + jlen])
    rest = data[20 + jlen:]

    targets = {i for i, nd in enumerate(doc.get("nodes", [])) if nd.get("name") in names}
    missing = set(names) - {doc["nodes"][i].get("name") for i in targets}
    if missing:
        raise ValueError(f"{src}: no nodes named {sorted(missing)}")
    removed = 0
    for anim in doc.get("animations", []):
        keep = [c for c in anim["channels"] if c["target"].get("node") not in targets]
        removed += len(anim["channels"]) - len(keep)
        used = sorted({c["sampler"] for c in keep})
        remap = {old: new for new, old in enumerate(used)}
        anim["samplers"] = [anim["samplers"][i] for i in used]
        for c in keep:
            c["sampler"] = remap[c["sampler"]]
        anim["channels"] = keep

    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    total = 12 + 8 + len(js) + len(rest)
    with open(dst, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(rest)
    return removed


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    n = strip(sys.argv[1], sys.argv[2], sys.argv[3:])
    print(f"removed {n} channels for {sys.argv[3:]} -> {sys.argv[2]}")
