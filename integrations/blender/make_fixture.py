"""Small scene with real animated geometry, no external assets or GPU required."""
import sys
from pathlib import Path

import bpy

def create(output, moving):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "BLENDER_WORKBENCH"
    s.render.resolution_x, s.render.resolution_y = 256, 144
    s.render.resolution_percentage = 100
    s.render.fps = 8
    s.frame_start, s.frame_end = 1, 8
    s.display.render_aa = "FXAA"
    s.display.shading.color_type = "OBJECT"
    s.display.shading.show_shadows = False
    s.display.shading.show_cavity = True
    s.display.shading.light = "STUDIO"
    s.display.shading.background_type = "WORLD"
    s.world = bpy.data.worlds.new("Slate")
    s.world.color = (.055, .065, .072)
    s.view_settings.view_transform = "Standard"
    s.unit_settings.system = "METRIC"

    bpy.ops.object.camera_add(location=(0, 0, 12))
    s.camera = bpy.context.object
    s.camera.data.type = "ORTHO"
    s.camera.data.ortho_scale = 8

    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, -.21))
    ground = bpy.context.object
    ground.name = "Stage"
    ground.scale = (4.6, 2.8, .16)
    ground.color = (.14, .24, .29, 1)

    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=.6, location=(-2, 0, .55))
    subject = bpy.context.object
    subject.name = "Marker"
    subject.color = (.85, .96, .30, 1)
    bpy.ops.mesh.primitive_torus_add(location=(.95, -.35, .1), major_radius=.48, minor_radius=.09)
    bpy.context.object.color = (.32,.64,.87,1)
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(-2, 0, 0))
    foot = bpy.context.object
    foot.name = "Foot Locator"
    bpy.ops.object.armature_add(location=(-2, 0, 0))
    rig = bpy.context.object
    rig.name = "Marker Rig"
    bpy.ops.object.mode_set(mode="EDIT")
    bone = rig.data.edit_bones[0]
    bone.name = "Support"
    bone.head, bone.tail = (0, 0, 0), (0, 0, .55)
    bpy.ops.object.mode_set(mode="OBJECT")

    for frame in range(1,9):
        x = -2 + .38 * (frame - 1) if moving else -2
        z = -.12 if moving else 0
        for obj, h in ((subject, .55 + z), (foot, z), (rig, z)):
            obj.location = (x, 0, h)
            obj.keyframe_insert(data_path="location", frame=frame)
    s.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(output.resolve()))

if __name__ == "__main__":
    path = Path(sys.argv[sys.argv.index("--")+1])
    path.mkdir(parents=True, exist_ok=False)
    create(path / "baseline.blend", False)
    create(path / "candidate.blend", True)

