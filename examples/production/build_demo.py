"""Create a synthetic scene for the FrameClause Blender smoke test."""
import bpy
import math
import sys
from mathutils import Vector
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
scene.render.engine="BLENDER_WORKBENCH"
scene.display.render_aa="OFF"
scene.display.shading.color_type="OBJECT"
scene.display.shading.show_shadows=True
scene.display.shading.show_cavity=True
scene.world=bpy.data.worlds.new("World")
for name,y0,y1,color in (("Copper",-1.6,1.6,(.8,.32,.13,1)),("Mint",1.6,-1.6,(.19,.65,.51,1))):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=.24,location=(0,y0,.46))
    obj=bpy.context.object
    obj.name=name
    obj.scale.z=1.85
    obj.color=color
    obj.keyframe_insert("location",frame=1)
    obj.location.y=y1
    obj.keyframe_insert("location",frame=8)
    for curve in obj.animation_data.action.fcurves:
        for point in curve.keyframe_points:
            point.interpolation="LINEAR"
bpy.ops.object.armature_add(location=(-.9,0,0))
rig=bpy.context.object
rig.name="DemoRig"
bone=rig.pose.bones[0]
bone.rotation_mode="XYZ"
bone.rotation_euler.x=math.radians(-45)
bone.keyframe_insert("rotation_euler",frame=1)
bone.rotation_euler.x=math.radians(35)
bone.keyframe_insert("rotation_euler",frame=8)
bpy.ops.mesh.primitive_cube_add(size=1,location=(-.9,0,0))
flag=bpy.context.object
flag.name="Demonstrator"
flag.parent=rig
flag.parent_type="BONE"
flag.parent_bone=bone.name
flag.location=(0,.22,0)
flag.scale=(.10,.50,.10)
flag.color=(.86,.73,.29,1)
bpy.ops.mesh.primitive_plane_add(size=12)
bpy.context.object.color=(.13,.17,.24,1)
bpy.ops.object.camera_add(location=(4.5,-6,6))
camera=bpy.context.object
camera.rotation_euler=(Vector((0,0,.2))-camera.location).to_track_quat("-Z","Y").to_euler()
camera.data.type="ORTHO"
camera.data.ortho_scale=5.7
scene.camera=camera
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--")+1])
