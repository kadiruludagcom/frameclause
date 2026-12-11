import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from frameclause.core import InputError
from frameclause.surface import digest, read_plan, surface_detail


class SurfaceTest(unittest.TestCase):
    def test_plan_is_bounded_and_single_target_per_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp)/"plan.json"
            row = dict(object="Wall", slot=0, expected_material="Stone", scale=25, strength=.2, distance=.005, color_variation=.1)
            plan.write_text(json.dumps(dict(version=1,targets=[row])))
            self.assertEqual(read_plan(plan), [row])
            for bad in ([row,row],[{**row,"slot":False}],[{**row,"distance":.1}],[{**row,"unexpected":True}]):
                plan.write_text(json.dumps(dict(version=1,targets=bad)))
                with self.assertRaises(InputError):
                    read_plan(plan)

    @unittest.skipUnless(shutil.which("blender"), "requires Blender")
    def test_actual_blender_slot_repair_preserves_shared_mesh_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene, plan = root/"source.blend", root/"plan.json"
            create = (
                "import bpy; s=bpy.context.object; s.name='Wall'; "
                "m=bpy.data.materials.new('Stone'); m.use_nodes=True; s.data.materials.clear(); "
                "s.data.materials.append(m); other=s.copy(); other.name='Unchanged'; bpy.context.collection.objects.link(other); "
                f"bpy.ops.wm.save_as_mainfile(filepath={str(scene)!r})"
            )
            blender = [shutil.which("blender"),"-b","--factory-startup","--disable-autoexec","--python-exit-code","3"]
            subprocess.run([*blender,"--python-expr",create],capture_output=True,check=True,timeout=60)
            original = digest(scene)
            row = dict(object="Wall",slot=0,expected_material="Stone",scale=26,strength=.25,distance=.008,color_variation=.11)
            plan.write_text(json.dumps(dict(version=1,targets=[row])))
            preview = surface_detail(scene,plan,root/"preview",dry=True)
            self.assertIsNone(preview["scene"])
            self.assertFalse((root/"preview"/"surface.blend").exists())
            info = surface_detail(scene,plan,root/"fixed")
            self.assertEqual(original, digest(scene))
            self.assertEqual(info["decision"],"applied")
            inspect = (
                "import bpy; a=bpy.data.objects['Wall']; b=bpy.data.objects['Unchanged']; "
                "assert a.data == b.data and b.material_slots[0].material.name == 'Stone'; "
                "m=a.material_slots[0].material; assert m.name != 'Stone'; "
                "n=next(n for n in m.node_tree.nodes if n.type=='BSDF_PRINCIPLED'); "
                "assert n.inputs['Normal'].links[0].from_node.type=='BUMP'; "
                "assert n.inputs['Base Color'].links[0].from_node.type=='VALTORGB'; "
                "assert not next(n for n in b.material_slots[0].material.node_tree.nodes if n.type=='BSDF_PRINCIPLED').inputs['Normal'].is_linked"
            )
            subprocess.run([*blender,str(root/"fixed"/"surface.blend"),"--python-expr",inspect],capture_output=True,check=True,timeout=60)
            plan.write_text(json.dumps(dict(version=1,targets=[{**row,"expected_material":"Wrong"}])))
            with self.assertRaises(InputError):
                surface_detail(scene,plan,root/"refused")
            self.assertFalse((root/"refused").exists())


if __name__ == "__main__":
    unittest.main()
