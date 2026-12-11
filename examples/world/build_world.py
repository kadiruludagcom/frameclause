"""Extend the synthetic production scene with a misaligned cart and a door."""
import bpy
import json
import math
import sys
from pathlib import Path

scene,trace=map(Path,sys.argv[sys.argv.index("--")+1:])
bpy.ops.wm.open_mainfile(filepath=str(scene))
bpy.ops.mesh.primitive_cube_add(size=.4,location=(1.,-1.,.28))
cart=bpy.context.object
cart.name="Cart"
cart.color=(.37,.44,.76,1)
bpy.ops.mesh.primitive_cube_add(size=.5,location=(1.6,1.,.5))
door=bpy.context.object
door.name="Door"
door.scale=(.09,1.,2.)
door.color=(.42,.28,.2,1)
samples=[]
for i in range(8):
    # All values actually become evaluated Blender keys.
    p=[1.13,-1+i*2/7,.28];angle=-12.+i*7
    cart.location=p
    cart.keyframe_insert("location",frame=i+1)
    door.rotation_euler.z=math.radians(angle)
    door.keyframe_insert("rotation_euler",index=2,frame=i+1)
    samples.append({"time":i/12,"channels":{"cart":p,"door":angle}})
data={"version":1,"samples":samples,
      "bindings":{"cart":{"object":"Cart","property":"position"},"door":{"object":"Door","property":"rot_z"}},
      "rules":[{"id":"cart-runs-on-rail","channel":"cart","type":"route",
                "points":[[1.,-1.,.28],[1.,1.,.28]],"max_error":.02,"repair_max":.2},
               {"id":"door-hinge","channel":"door","type":"range","min":0,"max":90,"repair_max":15}]}
trace.write_text(json.dumps(data,indent=2),encoding="utf-8")
bpy.ops.wm.save_as_mainfile(filepath=str(scene),compress=True)
