"""Export clean and deliberately distorted Blender armature traces headlessly."""
import json
from pathlib import Path
import sys

import bpy

def reach(arm, name, head, tail):
    bone = arm.edit_bones.new(name)
    bone.head, bone.tail = head, tail

def build(doc, broken):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 10
    scene.unit_settings.system = 'METRIC'
    arm = bpy.data.armatures.new('Articulated review rig')
    rig = bpy.data.objects.new('Anatomy pose', arm)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    elbow_left, shoulder_left = (1,0,0), (0,0,0)
    reach(arm, 'left_upper', shoulder_left, elbow_left)
    reach(arm, 'left_fore', elbow_left, (1,-2 if broken else 1,0))
    reach(arm, 'right_upper', (0,-2,0), (1.3 if broken else .8,-2,0))
    reach(arm, 'bend_normal', (0,0,0), (0,0,1))
    bpy.ops.object.mode_set(mode='OBJECT')
    sample_names = {
        'shoulder_l': ('left_upper','head'), 'elbow_l': ('left_upper','tail'),
        'wrist_l': ('left_fore','tail'), 'shoulder_r': ('right_upper','head'),
        'elbow_r': ('right_upper','tail'), 'normal_root': ('bend_normal','head'),
        'normal_tip': ('bend_normal','tail'),
    }
    result = dict(doc, samples=[])
    for frame in range(1,6):
        rig.location.x = .05*(frame-1)
        rig.rotation_euler.y = .23*(frame-1)
        rig.keyframe_insert(data_path='location', frame=frame)
        rig.keyframe_insert(data_path='rotation_euler', frame=frame)
    for frame in range(1,6):
        scene.frame_set(frame)
        ev = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        result['samples'].append({
            'time':(frame-1)/10,
            'joints': {key: [round(x,8) for x in ev.matrix_world @ getattr(ev.pose.bones[name], end)]
                       for key,(name,end) in sample_names.items()},
        })
    return result

if __name__ == '__main__':
    base = Path(__file__).resolve().parent
    out = Path(sys.argv[sys.argv.index('--')+1])
    out.mkdir(parents=True,exist_ok=False)
    doc = json.loads((base/'anatomy-clean.json').read_text(encoding='utf-8'))
    for name, broken in [('clean',False),('broken',True)]:
        (out/f'{name}.json').write_text(json.dumps(build(doc, broken),indent=2)+'\n',encoding='utf-8')
