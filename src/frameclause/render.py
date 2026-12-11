"""Local trusted-scene adapter. Does not accept Python, shell strings or remote paths."""
from __future__ import annotations


from pathlib import Path
from shutil import which
from subprocess import run, TimeoutExpired, DEVNULL

from .agent import save_json
from .core import InputError, probe
from .motion_repair import normalize, number, read_motion, repair_motion


def produce(scene: Path, plan: Path, out: Path, *, dry=False, world=None, soundtrack=None, audio_contract=None):
    scene, out = scene.resolve(), out.absolute()
    if not scene.is_file() or scene.suffix.lower() != ".blend":
        raise InputError("Supply a trusted local .blend scene.")
    data = read_motion(plan)
    fixed, receipt = repair_motion(data)
    raw = normalize(data)
    axes = data.get("joint_limits", [])
    bindings = data.get("objects", {})
    if (not isinstance(bindings, dict) or set(bindings) != {t["id"] for t in raw["tracks"]}
            or any(not isinstance(v, str) or not 1 <= len(v) <= 63 for v in bindings.values())
            or len(set(bindings.values())) != len(bindings)):
        raise InputError("Map each track ID to a distinct Blender object name.")
    if not isinstance(axes, list) or len(axes) > 32:
        raise InputError("Expected up to 32 local joint limits.")
    limits = []
    seen = set()
    for item in axes:
        if not isinstance(item, dict):
            raise InputError("Invalid joint limit.")
        arm, bone, axis = (item.get(k) for k in ("armature","bone","axis"))
        if (not all(isinstance(v,str) and 1 <= len(v) <= 63 for v in (arm,bone))
                or axis not in ("X","Y","Z") or (arm,bone,axis) in seen):
            raise InputError("Supply a unique armature/bone/axis for each limit.")
        seen.add((arm,bone,axis))
        lo, hi = [number(item.get(k), -179, 179) for k in ("min_deg","max_deg")]
        if lo > hi:
            raise InputError("Joint minimum cannot exceed maximum.")
        limits.append(dict(armature=arm,bone=bone,axis=axis,min_deg=lo,max_deg=hi))
    profile = data.get("render", {})
    if not isinstance(profile,dict):
        raise InputError("render must be an object.")
    def integer(key, default, lo, hi):
        v = profile.get(key,default)
        if type(v) is not int or not lo <= v <= hi:
            raise InputError(f"Invalid render setting: {key}.")
        return v
    fps=integer("fps",24,12,60)
    width,height=integer("width",1080,64,2160),integer("height",1920,64,3840)
    end=integer("frames",120,2,min(600,20*fps))
    if width%2 or height%2 or abs(raw["times"][0])>1e-8 or abs(raw["times"][-1]-(end-1)/fps)>1e-6:
        raise InputError("Even output sizes and motion coverage of the entire render are required.")
    world_job=None
    if world is not None:
        from .world import world_check
        world_doc=read_motion(world)
        candidate,world_result=world_check(world_doc,repair=True)
        trace=candidate["samples"]
        if len(trace)!=end or any(abs(f["time"]-i/fps)>1e-6 for i,f in enumerate(trace)):
            raise InputError("Production world trace requires one sample per output frame.")
        fields=world_doc.get("bindings",{})
        changed={f["channel"] for f in world_result["applied"]}
        if (not isinstance(fields,dict) or len(fields)>32 or not changed<=fields.keys()
            or any(not isinstance(row,dict) or set(row)!={"object","property"} for row in fields.values())):
            raise InputError("Provide Blender bindings for all repaired world channels.")
        pairs=[]
        for channel,row in fields.items():
            ob,prop=row["object"],row["property"]
            if not isinstance(ob,str) or not 1<=len(ob)<=63 or prop not in ("position","rot_x","rot_y","rot_z","light_power"):
                raise InputError("Unknown Blender world binding.")
            if ob in bindings.values() and channel in changed and prop=="position":
                raise InputError("A world route may not override a blocking track.")
            if any(channel not in x["channels"] for x in trace):
                raise InputError("Every bound signal needs evidence for every output frame.")
            for seq in (trace,world_doc["samples"]):
                for item in seq:
                    value=item["channels"][channel]
                    if prop=="position":
                        from .world import xyz
                        xyz(value)
                    else:
                        number(value,-1e5,1e5)
            pairs.append((ob,prop))
        if len(set(pairs))!=len(pairs):
            raise InputError("Blender world bindings must be unique.")
        receipt["world"]=world_result
        if world_result["exit_code"]:
            receipt.update(decision="needs_review",exit_code=2)
        world_job=dict(bindings=fields,changed=sorted(changed),before=world_doc["samples"],after=trace)
    if soundtrack is not None:
        soundtrack=soundtrack.resolve()
        if not soundtrack.is_file() or soundtrack.suffix.lower()!=".wav":
            raise InputError("The soundtrack must be a locally authored WAV mix.")
    if audio_contract is not None and soundtrack is None:
        raise InputError("Audio checks require an explicit WAV soundtrack.")
    audio_plan=read_motion(audio_contract) if audio_contract is not None else {"required":True,"max_peak_dbfs":-.1}
    if soundtrack is not None:
        from .sound import validate_sound
        audio_plan=validate_sound(audio_plan)
        if audio_plan["stream"]!=0:
            raise InputError("The production mix checks its first audio stream only.")
        if audio_plan.get("end",end/fps)>end/fps+.001:
            raise InputError("The audio check window must end within the rendered video.")
    if soundtrack is not None and not dry:
        from .sound import evaluate_sound, _length
        if _length(soundtrack)[0]+.005<end/fps:
            raise InputError("WAV soundtrack is shorter than the scene; implicit silence is not added.")
        receipt["audio_source"]=evaluate_sound(soundtrack,{**audio_plan,"end":audio_plan.get("end",end/fps)})
        if receipt["audio_source"]["exit_code"]:
            receipt.update(decision="needs_review",exit_code=2)
    blender, ffmpeg = which("blender"), which("ffmpeg")
    if not dry and (not blender or not ffmpeg):
        raise InputError("Blender and FFmpeg must be installed on PATH.")
    out.mkdir(parents=True,exist_ok=False)
    save_json(out/"motion-fixed.json",fixed)
    if receipt["exit_code"] or dry:
        if dry and not receipt["exit_code"]:
            receipt.update(decision="planned",preview=None)
        save_json(out/"production-result.json",receipt)
        return receipt
    job=dict(raw=raw,fixed=fixed,objects=bindings,joint_limits=limits,fps=fps,width=width,height=height,end=end,world=world_job)
    save_json(out/"render-job.json",job)
    with (out/"render.log").open("wb") as log:
        command=[blender,"--background","--factory-startup","--disable-autoexec",str(scene),
                 "--threads","6","--python-exit-code","3","--python",str(Path(__file__).with_name("blender_production.py")),
                 "--",str(out)]
        try:
            status=run(command,cwd=out,stdin=DEVNULL,stdout=log,stderr=log,timeout=900).returncode
            if status or not (out/"scene-repaired.blend").is_file():
                raise InputError("Blender preflight or render failed; see render.log.")
            target=out/"preview.mp4"
            args=[ffmpeg,"-nostdin","-v","error","-f","image2","-framerate",str(fps),
                  "-start_number","1","-i",str(out/"frames"/"frame-%04d.png")]
            if soundtrack is not None:
                args+=["-protocol_whitelist","file","-f","wav","-i",str(soundtrack),
                       "-map","0:v:0","-map","1:a:0","-c:a","aac","-b:a","192k","-t",f"{end/fps:.9f}"]
            args+=["-frames:v",str(end),"-c:v","libx264","-pix_fmt","yuv420p","-movflags","+faststart",str(target)]
            status=run(args,stdin=DEVNULL,stdout=log,stderr=log,timeout=120).returncode
            if status or not target.is_file():
                raise InputError("FFmpeg encoding failed; see render.log.")
            meta=probe(target)
            if soundtrack is not None:
                receipt["audio_encoded"]=evaluate_sound(target,{**audio_plan,"end":audio_plan.get("end",end/fps)})
                if receipt["audio_encoded"]["exit_code"]:
                    raise InputError("Encoded soundtrack did not pass the audio check.")
            if (meta.width,meta.height)!=(width,height) or abs(meta.duration-end/fps)>.6/fps:
                raise InputError("Encoded video does not match the requested canvas or duration.")
        except (InputError, TimeoutExpired) as err:
            # Never expose an incomplete candidate under the preview filename.
            (out/"preview.mp4").unlink(missing_ok=True)
            receipt.update(decision="needs_review",exit_code=2,error=str(err))
            save_json(out/"production-result.json",receipt)
            return receipt
    from .motion_repair import read_motion as read_json
    receipt.update(decision="preview_ready",preview="preview.mp4",scene="scene-repaired.blend",
                   blender_evidence=read_json(out/"evaluated.json"))
    save_json(out/"production-result.json",receipt)
    return receipt
