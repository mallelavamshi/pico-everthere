import json, struct, sys
p = sys.argv[1]
b = open(p, "rb").read()
magic, ver, length = struct.unpack("<III", b[:12])
clen, ctype = struct.unpack("<II", b[12:20])
j = json.loads(b[20:20 + clen])
print("bytes", len(b), "meshes", len(j.get("meshes", [])), "nodes", len(j["nodes"]), "materials", len(j.get("materials", [])), "images", len(j.get("images", [])), "textures", len(j.get("textures",[])))
for s in j.get("skins", []): print("skin joints", len(s["joints"]), "skeleton", s.get("skeleton"))
acc = j["accessors"]
for a in j.get("animations", []):
    tmax = 0
    for smp in a["samplers"]:
        tmax = max(tmax, acc[smp["input"]].get("max", [0])[0])
    print("anim", a["name"], "channels", len(a["channels"]), "dur %.2fs" % tmax)
for m in j.get("meshes", []):
    tn = m.get("extras", {}).get("targetNames")
    print("mesh", m["name"], "prims", len(m["primitives"]), "targets", len(m["primitives"][0].get("targets", [])), (tn[:4] + ["..."]) if tn else "")
print("images:", [(i.get("name"), i.get("mimeType")) for i in j.get("images", [])])
print("alpha modes:", [(m["name"], m.get("alphaMode", "OPAQUE")) for m in j.get("materials", [])])
print("extensions used:", j.get("extensionsUsed"))
