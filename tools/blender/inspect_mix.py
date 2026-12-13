import bpy, json
MATS = ["Bot_Pl-SkirtB07_M","Bot_SokSho01_M","Fot_Ac_BootM01_M","Hed_Brow_M","Hed_Eye_M","Hed_Hair-21A_Ponytail02_M","Hed_Las01_M","Hed_Tet01_M","Hed_clr_M","Top_Coat201_M","Top_Scarf01_Mi","Top_Tia01A_M","Top_Tshi05_M","Bot_Pnty01_M"]
def run():
    out = {}
    for mn in MATS:
        nt = bpy.data.materials[mn].node_tree
        e = []
        for n in nt.nodes:
            if n.type == "MIX":
                f = n.inputs[0]
                e.append({"mix": n.name, "dtype": n.data_type, "blend": n.blend_type, "factor": None if f.is_linked else round(f.default_value, 3), "factor_linked": f.is_linked})
            if n.type == "HUE_SAT":
                e.append({"hsv": n.name, "h": n.inputs["Hue"].default_value, "s": n.inputs["Saturation"].default_value, "v": n.inputs["Value"].default_value, "fac": n.inputs["Fac"].default_value})
            if n.type == "BSDF_PRINCIPLED":
                e.append({"bsdf": n.name, "base": list(n.inputs["Base Color"].default_value)[:3], "rough": n.inputs["Roughness"].default_value, "alpha": n.inputs["Alpha"].default_value,
                          "sss": n.inputs["Subsurface Weight"].default_value if "Subsurface Weight" in n.inputs else None, "coat": n.inputs["Coat Weight"].default_value if "Coat Weight" in n.inputs else None})
        out[mn] = e
    return out
if __name__ == "__main__":
    print("@@JSON@@" + json.dumps(run(), default=str))
