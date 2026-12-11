"""Save FrameClause traces from parented, Blender-evaluated prop/contact locators."""
import json
from pathlib import Path
import sys

import bpy

def make(scene, name, xyz, parent=None):
    item=bpy.data.objects.new(name,None)
    scene.collection.objects.link(item)
    item.parent=parent
    item.location=xyz
    return item


def render_trace(doc, broken):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s=bpy.context.scene
    s.render.fps=10
    s.unit_settings.system='METRIC'
    origin=make(s,'platform',(0,0,0))
    locators={
        'platform':origin,
        'platform_x':make(s,'reference tangent',(1,0,0),origin),
        'platform_y':make(s,'reference bitangent',(.05,1,0),origin),
        'sole':make(s,'sole',(.22,-.07,0),origin),
        'handle':make(s,'handle',(.3,.4,1),origin),
        'finger':make(s,'finger',(.3,.4,1),origin),
    }
    for i in range(6):
        n=i+1
        origin.location=(i*.17,i*.05,i*.10)
        origin.rotation_euler=(i*.13,i*.07,i*.27)
        origin.keyframe_insert(data_path='location',frame=n)
        origin.keyframe_insert(data_path='rotation_euler',frame=n)
        locators['sole'].location=(.54 if broken and i==3 else .22,-.07,
                                  .18 if broken and i==3 else -.10 if broken and i==4 else 0)
        locators['finger'].location=(.3,.4,1.17 if broken and i==3 else 1)
        for name in ('sole','finger'):
            locators[name].keyframe_insert(data_path='location',frame=n)
    samples=[]
    for i in range(6):
        s.frame_set(i+1)
        deps=bpy.context.evaluated_depsgraph_get()
        samples.append({'time':i/10,'joints':{k:list(v.evaluated_get(deps).matrix_world.translation)
                         for k,v in locators.items()}})
    return dict(doc,samples=samples)


if __name__=='__main__':
    base=Path(__file__).resolve().parent
    out=Path(sys.argv[sys.argv.index('--')+1])
    out.mkdir(parents=True,exist_ok=False)
    doc=json.loads((base/'contact-clean.json').read_text(encoding='utf-8'))
    for name,broken in [('clean',False),('broken',True)]:
        (out/f'{name}.json').write_text(json.dumps(render_trace(doc,broken),indent=2)+'\n',encoding='utf-8')
