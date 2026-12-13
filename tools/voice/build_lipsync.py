import json, sys, wave, struct, math, os
D = sys.argv[1]
raw = json.loads(open(os.path.join(D, "visemes_raw.json"), encoding="utf-8-sig").read())
SAPI_TO_VRC = {0: "vrc.v_sil", 1: "vrc.v_aa", 2: "vrc.v_aa", 3: "vrc.v_oh", 4: "vrc.v_ee", 5: "vrc.v_rr", 6: "vrc.v_ih", 7: "vrc.v_ou",
               8: "vrc.v_oh", 9: "vrc.v_aa", 10: "vrc.v_oh", 11: "vrc.v_aa", 12: "vrc.v_sil", 13: "vrc.v_rr", 14: "vrc.v_nn", 15: "vrc.v_ss",
               16: "vrc.v_ch", 17: "vrc.v_th", 18: "vrc.v_ff", 19: "vrc.v_dd", 20: "vrc.v_kk", 21: "vrc.v_pp"}
out = {"rate_env_hz": 50, "lines": {}}
for k, v in raw.items():
    w = wave.open(os.path.join(D, k + ".wav"))
    sr, n = w.getframerate(), w.getnframes()
    data = struct.unpack("<%dh" % n, w.readframes(n))
    hop = sr // 50
    env = []
    for i in range(0, n, hop):
        seg = data[i:i + hop]
        rms = math.sqrt(sum(x * x for x in seg) / max(1, len(seg))) / 32768.0
        env.append(rms)
    peak = max(env) or 1.0
    env = [round(min(1.0, e / (peak * 0.7)), 3) for e in env]
    vis = v["visemes"] if isinstance(v["visemes"], list) else [v["visemes"]]
    cues = [[int(c["t"]), int(c["d"]), SAPI_TO_VRC.get(int(c["v"]), "vrc.v_sil")] for c in vis]
    out["lines"][k] = {"text": v["text"], "duration_ms": int(n * 1000 / sr), "cues": cues, "env": env}
    print(k, "dur", out["lines"][k]["duration_ms"], "cues", len(cues), "env", len(env))
json.dump(out, open(os.path.join(D, "lipsync.json"), "w"), separators=(",", ":"))
print("written", os.path.getsize(os.path.join(D, "lipsync.json")))
