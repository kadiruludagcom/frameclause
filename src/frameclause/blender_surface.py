"""Fixed Blender worker for the explicit surface-detail plan."""
import json
from pathlib import Path
import sys


def apply(root, dry):
    import bpy
    rows = json.loads((root/"targets.json").read_text(encoding="utf-8"))
    planned = []
    for row in rows:
        obj = bpy.data.objects.get(row["object"])
        i = row["slot"]
        if not obj or obj.type != "MESH" or obj.library or obj.override_library or obj.data.library or len(obj.material_slots) <= i:
            raise ValueError(f"Missing or unsupported local mesh slot: {row['object']}[{i}].")
        slot = obj.material_slots[i]
        mat = slot.material
        if not mat or mat.name != row["expected_material"] or mat.library or mat.override_library or not mat.use_nodes:
            raise ValueError(f"Expected local material not found: {row['object']}[{i}].")
        if mat.node_tree.animation_data:
            raise ValueError(f"Animated material requires manual review: {mat.name}.")
        principled = [n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"]
        active = [n for n in mat.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output]
        if (len(principled) != 1 or len(active) != 1
                or len(active[0].inputs["Surface"].links) != 1
                or active[0].inputs["Surface"].links[0].from_node != principled[0]):
            raise ValueError(f"Expected one Principled shader at active output: {mat.name}.")
        bsdf = principled[0]
        if bsdf.inputs["Normal"].is_linked or (row["color_variation"] and bsdf.inputs["Base Color"].is_linked):
            raise ValueError(f"Existing normal or color network would need review: {mat.name}.")
        planned.append((row,slot,mat,bsdf.name))
    result = []
    for row,slot,mat,node_name in planned:
        hit = dict(row)
        if not dry:
            copy = mat.copy()
            copy.name = f"{mat.name} · FrameClause detail"
            n, links = copy.node_tree.nodes, copy.node_tree.links
            bsdf = n[node_name]
            coords = n.new("ShaderNodeTexCoord")
            noise = n.new("ShaderNodeTexNoise")
            bump = n.new("ShaderNodeBump")
            for node, xy in ((coords,(-970,120)),(noise,(-760,120)),(bump,(-360,-130))):
                node.location = xy
            noise.inputs["Scale"].default_value = row["scale"]
            noise.inputs["Detail"].default_value = 2.0
            bump.inputs["Strength"].default_value = row["strength"]
            bump.inputs["Distance"].default_value = row["distance"]
            links.new(coords.outputs["Object"], noise.inputs["Vector"])
            links.new(noise.outputs["Fac"], bump.inputs["Height"])
            links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
            if row["color_variation"]:
                ramp = n.new("ShaderNodeValToRGB")
                ramp.location = (-520,180)
                base = list(bsdf.inputs["Base Color"].default_value)
                amp = row["color_variation"]
                for point,factor in zip(ramp.color_ramp.elements,(1-amp,1+amp)):
                    point.color = [min(1,max(0,v*factor)) for v in base[:3]]+[base[3]]
                links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
                links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
            slot.link = "OBJECT"
            slot.material = copy
            hit.update(result_material=copy.name)
        result.append(hit)
    if not dry:
        dest = root/"surface.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=True)
        bpy.ops.wm.open_mainfile(filepath=str(dest), use_scripts=False)
        for row in result:
            mat = bpy.data.objects[row["object"]].material_slots[row["slot"]].material
            if mat.name != row["result_material"] or not any(n.type == "BUMP" for n in mat.node_tree.nodes):
                raise ValueError("Saved material assignment did not survive reopen.")
    (root/"verified.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    root = Path(args[0])
    try:
        apply(root, bool(int(args[1])))
    except ValueError as exc:
        (root/"blocked.txt").write_text(str(exc), encoding="utf-8")
        sys.exit(3)
