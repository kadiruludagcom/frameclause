"""Runs only inside Blender via the trusted local adapter."""
import bpy
import json
import math
import sys
from pathlib import Path
from mathutils import Vector

out=Path(sys.argv[sys.argv.index("--")+1])
job=json.loads((out/"render-job.json").read_text())
scene=bpy.context.scene
if not scene.camera:
    raise ValueError("Scene needs an active camera.")
fps=job["fps"]
scene.render.fps=fps
scene.render.fps_base=1
scene.frame_start=1
scene.frame_end=job["end"]
scene.frame_step=1
objects={k:scene.objects.get(v) for k,v in job["objects"].items()}
if any(o is None for o in objects.values()):
    raise ValueError("A bound root object is missing from the Blender scene.")

def set_time(time):
    frame=1+time*fps
    i=math.floor(frame+1e-8)
    scene.frame_set(i,subframe=max(0,frame-i))
    bpy.context.view_layer.update()

def validate(trackset):
    # Compare every render frame, including the times between input samples.
    ts=trackset["times"]
    j=0
    for frame in range(1,job["end"]+1):
        t=(frame-1)/fps
        while j<len(ts)-2 and t>ts[j+1]:
            j+=1
        u=max(0,min(1,(t-ts[j])/(ts[j+1]-ts[j])))
        set_time(t)
        graph=bpy.context.evaluated_depsgraph_get()
        for row in trackset["tracks"]:
            target=Vector(row["points"][j]).lerp(Vector(row["points"][j+1]),u)
            measured=objects[row["id"]].evaluated_get(graph).matrix_world.translation
            if (measured-target).length>.005:
                raise ValueError(f"World position disagrees with supplied trace: {row['id']} frame {frame} (>5 mm).")

validate(job["raw"])
for b,a in zip(job["raw"]["tracks"],job["fixed"]["tracks"]):
    delta=a["points"][0][0]-b["points"][0][0]
    if abs(delta)<1e-8:
        continue
    ob=objects[b["id"]]
    if ob.parent is not None or len(ob.constraints):
        raise ValueError("Automatic offset needs an unparented, unconstrained scene root.")
    empty=bpy.data.objects.new("FrameClause route offset "+b["id"],None)
    scene.collection.objects.link(empty)
    ob.parent=empty
    empty.location.x=delta

world=job.get("world")
world_verified=[]
if world:
    def bind(record):
        ob=scene.objects.get(record["object"])
        prop=record["property"]
        if not ob or (prop=="light_power" and ob.type!="LIGHT"):
            raise ValueError("A world binding does not resolve to a compatible scene object.")
        if prop.startswith("rot_") and ob.rotation_mode!="XYZ":
            raise ValueError("Rotation channels require XYZ Euler.")
        return ob,prop

    def audit(samples):
        for item in samples:
            set_time(item["time"])
            dep=bpy.context.evaluated_depsgraph_get()
            for channel,record in world["bindings"].items():
                ob,prop=bind(record)
                ob=ob.evaluated_get(dep)
                expected=item["channels"][channel]
                if prop=="position":
                    err=(ob.matrix_world.translation-Vector(expected)).length
                elif prop=="light_power":
                    err=abs(ob.data.energy-expected)
                else:
                    err=abs(math.degrees(ob.rotation_euler["xyz".index(prop[-1])])-expected)
                if err>(.005 if prop=="position" else .05):
                    raise ValueError(f"Evaluated world binding differs for {channel} at {item['time']:.3f}s.")
    audit(world["before"])
    for channel in world["changed"]:
        ob,prop=bind(world["bindings"][channel])
        if ob.parent or len(ob.constraints) or (ob.animation_data and (len(ob.animation_data.drivers) or len(ob.animation_data.nla_tracks))):
            raise ValueError("World repair requires a simple root without a parent, constraints, drivers or NLA.")
        if prop=="light_power" and (ob.data.users!=1 or (ob.data.animation_data and (len(ob.data.animation_data.drivers) or len(ob.data.animation_data.nla_tracks)))):
            raise ValueError("Light power repair requires an unshared light with no drivers or NLA.")
        for index,item in enumerate(world["after"], start=1):
            set_time(item["time"])
            value=item["channels"][channel]
            if prop=="position":
                ob.location=Vector(value)
                ob.keyframe_insert("location",frame=index)
            elif prop=="light_power":
                ob.data.energy=value
                ob.data.keyframe_insert("energy",frame=index)
            else:
                axis="xyz".index(prop[-1])
                ob.rotation_euler[axis]=math.radians(value)
                ob.keyframe_insert("rotation_euler",index=axis,frame=index)
    world_verified=sorted(world["bindings"])

groups={}
for item in job["joint_limits"]:
    arm=scene.objects.get(item["armature"])
    bone=arm.pose.bones.get(item["bone"]) if arm and arm.type=="ARMATURE" else None
    if not bone or bone.rotation_mode!="XYZ" or len(bone.constraints):
        raise ValueError("Joint repair needs a named unconstrained XYZ Euler FK bone.")
    groups.setdefault((arm.name,bone.name),[]).append(item)

def measure():
    worst={}
    for frame in range(1,job["end"]+1):
        set_time((frame-1)/fps)
        dep=bpy.context.evaluated_depsgraph_get()
        for (an,bn), items in groups.items():
            arm=scene.objects[an].evaluated_get(dep)
            bone=arm.pose.bones[bn]
            local=arm.convert_space(pose_bone=bone,matrix=bone.matrix,from_space="POSE",to_space="LOCAL")
            euler=local.to_euler("XYZ")
            for item in items:
                a=item["axis"]
                value=math.degrees(euler["XYZ".index(a)])
                excess=max(item["min_deg"]-value,value-item["max_deg"],0)
                key=(an,bn,a)
                peak=worst.get(key,(0.,1))
                if key not in worst or excess>peak[0]:
                    worst[key]=(excess,frame)
    return worst

pre=measure()
for (an,bn),items in groups.items():
    bone=scene.objects[an].pose.bones[bn]
    c=bone.constraints.new("LIMIT_ROTATION")
    c.name="FrameClause authored joint envelope"
    c.owner_space="LOCAL"
    if hasattr(c,"euler_order"):
        c.euler_order="XYZ"
    for item in items:
        a=item["axis"].lower()
        setattr(c,"use_limit_"+a,True)
        setattr(c,"min_"+a,math.radians(item["min_deg"]))
        setattr(c,"max_"+a,math.radians(item["max_deg"]))

validate(job["fixed"])
if world:
    audit(world["after"])
post=measure()
checked=[dict(armature=k[0],bone=k[1],axis=k[2],before_excess_deg=pre[k][0],
              before_frame=pre[k][1],after_excess_deg=v[0]) for k,v in post.items()]
(out/"evaluated.json").write_text(json.dumps({"world_positions_verified_frames":job["end"],"joint_limits":checked,"world_verified":world_verified},indent=2))
if any(v[0]>.4 for v in post.values()):
    raise ValueError("Evaluated Blender pose still breaks an authored joint limit.")
scene.frame_set(1)
scene.render.resolution_x=job["width"]
scene.render.resolution_y=job["height"]
scene.render.resolution_percentage=100
scene.render.use_sequencer=False
scene.render.image_settings.file_format="PNG"
scene.render.filepath="//frames/frame-"
bpy.ops.wm.save_as_mainfile(filepath=str(out/"scene-repaired.blend"),compress=True)
bpy.ops.render.render(animation=True)
