"""Command line and evidence reports for FrameClause."""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

from . import __version__
from .core import InputError, Report, analyze, read_contract


def report_html(report: Report) -> str:
    esc = html.escape
    chunks = []
    for f in report.findings:
        timing = f"{f.start:.3f}s – {f.end:.3f}s" if f.start is not None and f.end is not None else ""
        images = "".join(f'<a href="{esc(x,quote=True)}"><img src="{esc(x,quote=True)}" alt="Highlighted evidence frame"></a>' for x in f.evidence)
        if f.evidence_clip:
            images += f'<p><a href="{esc(f.evidence_clip,quote=True)}">Open evidence clip</a></p>'
        details = " ".join(str(s) for s in [timing, f.message, f.expected or ""] if s)
        chunks.append(f'<article><h2>{esc(f.rule)} <span class="{esc(f.status,quote=True)}">{esc(f.status.upper())}</span></h2><p>{esc(details)}</p><div>{images}</div></article>')
    m=report.video
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>FrameClause report</title>
<style>
:root{color-scheme:dark}body{font:16px system-ui;color:#edeef0;background:#15171c;margin:32px auto;padding:0 18px;max-width:880px}
h1{font-size:42px;margin:0}h2{font-size:19px}h2 span{font-size:13px;padding:4px 7px;margin-left:9px;border-radius:5px;background:#282a31}
article{border-top:1px solid #3a3e48;margin:25px 0;padding-top:10px}img{max-height:245px;max-width:46%;margin-right:12px;border-radius:6px}
.pass{color:#97e5c1}.fail{color:#ffad97}.inconclusive{color:#ffd986}p{line-height:1.55}
</style><main><h1>FrameClause</h1>'''+f'<p>{esc(report.path)} · {m.width} × {m.height} · {m.duration:.3f}s · sampled at {report.sample_fps} fps</p>'+''.join(chunks)+'</main></html>'


def write_report(r:Report,out:Path) -> None:
    (out/"report.json").write_text(json.dumps(r.export(),indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    (out/"report.html").write_text(report_html(r),encoding="utf-8")


def main(argv: list[str] | None=None) -> int:
    parser=argparse.ArgumentParser(prog="frameclause",description="Check local video, GIF, numbered PNGs or rig telemetry against explicit rules.")
    parser.add_argument("--version",action="version",version=f"%(prog)s {__version__}")
    sub=parser.add_subparsers(dest="command",required=True)
    motion=sub.add_parser("motion-repair",help="Find path intersections and apply bounded, authorized lane shifts.")
    motion.add_argument("plan",type=Path)
    motion.add_argument("--out",type=Path,required=True)
    motion.add_argument("--json",action="store_true")
    prod=sub.add_parser("produce",help="Apply motion and FK limits in a trusted Blender scene and render an MP4 preview.")
    prod.add_argument("scene",type=Path)
    prod.add_argument("--plan",type=Path,required=True)
    prod.add_argument("--out",type=Path,required=True)
    prod.add_argument("--dry-run",action="store_true")
    prod.add_argument("--world",type=Path,help="Frame-aligned world trace with Blender bindings.")
    prod.add_argument("--soundtrack",type=Path,help="Local WAV soundtrack; muxes and checks the encoded output.")
    prod.add_argument("--audio-contract",type=Path,help="Optional audio-check contract.")
    prod.add_argument("--json",action="store_true")
    txtfix=sub.add_parser("text-repair",help="Apply controlled caption and overlay text edits to a new trace.")
    txtfix.add_argument("trace",type=Path)
    txtfix.add_argument("--out",type=Path,required=True)
    txtfix.add_argument("--apply-exact",action="store_true",help="Also apply explicitly authored exact wording.")
    txtfix.add_argument("--json",action="store_true")
    for name in ("world-check","world-repair"):
        world=sub.add_parser(name,help="Check environment and object signals; world-repair writes bounded draft corrections.")
        world.add_argument("trace",type=Path)
        world.add_argument("--out",type=Path,required=True)
        world.add_argument("--json",action="store_true")
    dr=sub.add_parser("doctor",help="Check local tools and optional adapters without changing anything.")
    dr.add_argument("--json",action="store_true")
    repair=sub.add_parser("repair-media",help="Fit to a no-crop canvas or reduce audio peaks, without Blender.")
    repair.add_argument("video",type=Path)
    repair.add_argument("--out",type=Path,required=True)
    repair.add_argument("--canvas",choices=["portrait","landscape","square"])
    repair.add_argument("--max-peak-dbfs",type=float)
    repair.add_argument("--dry-run",action="store_true")
    repair.add_argument("--json",action="store_true")
    editorial=sub.add_parser("visual-review",help="Collect color frames and timed visual cues for editorial review.")
    editorial.add_argument("video",type=Path)
    editorial.add_argument("--out",type=Path,required=True)
    editorial.add_argument("--sequence-fps",type=float,help="Required for a numbered PNG sequence.")
    editorial.add_argument("--json",action="store_true")
    first=sub.add_parser("quickstart",help="Make a synthetic clip, repair it and write a review pack.")
    first.add_argument("--out",type=Path,required=True)
    first.add_argument("--json",action="store_true")
    check=sub.add_parser("check",help="Analyze a video and write JSON, HTML and evidence PNGs.")
    check.add_argument("video",type=Path)
    spec=check.add_mutually_exclusive_group(required=True)
    spec.add_argument("--contract",type=Path)
    spec.add_argument("--shot-list",type=Path)
    check.add_argument("--sequence-fps",type=float,help="Required for a numbered PNG directory.")
    check.add_argument("--clips",action="store_true",help="Write up to four short, silent clips for failed temporal checks.")
    build=sub.add_parser("compile",help="Compile shot intent into a normalized v1 contract on stdout.")
    build.add_argument("shot_list",type=Path)
    build.set_defaults(json=True)
    check.add_argument("--out",type=Path,required=True,help="New output directory; existing directories are not overwritten.")
    check.add_argument("--json",action="store_true",help="Emit a machine-readable outcome on stdout.")
    check.add_argument("--hash-input",action="store_true",help="Record the SHA-256 of the local input.")
    inspect=sub.add_parser("inspect",help="Create a contact sheet, cut candidates, and a starter contract without a GUI.")
    inspect.add_argument("video",type=Path)
    inspect.add_argument("--out",type=Path,required=True)
    inspect.add_argument("--sequence-fps",type=float)
    inspect.add_argument("--photos",type=int,default=8)
    inspect.add_argument("--json",action="store_true")
    mcp=sub.add_parser("mcp",help="Start the local agent MCP server over stdio.")
    mcp.add_argument("--root",type=Path,required=True,help="Dedicated workspace containing the allowed videos/contracts.")
    ab=sub.add_parser("compare",help="Run one contract on two videos and report fixes or regressions.")
    ab.add_argument("baseline",type=Path)
    ab.add_argument("candidate",type=Path)
    ab_spec=ab.add_mutually_exclusive_group(required=True)
    ab_spec.add_argument("--contract",type=Path)
    ab_spec.add_argument("--shot-list",type=Path)
    ab.add_argument("--candidate-shot-list",type=Path,help="Use new time ranges and regions for the same checks.")
    ab.add_argument("--sequence-fps",type=float,help="Baseline PNG sequence rate.")
    ab.add_argument("--candidate-sequence-fps",type=float,help="Candidate PNG sequence rate.")
    ab.add_argument("--clips",action="store_true")
    ab.add_argument("--out",type=Path,required=True)
    ab.add_argument("--json",action="store_true")
    studio=sub.add_parser("studio",help="Open the local timeline and region editor.")
    studio.add_argument("video",type=Path)
    studio.add_argument("--baseline",type=Path)
    studio.add_argument("--contract",type=Path)
    studio.add_argument("--port",type=int,default=0)
    studio.add_argument("--no-open",action="store_true")
    valid=sub.add_parser("validate",help="Validate a contract without opening a video.")
    valid.add_argument("contract",type=Path)
    rig=sub.add_parser("rig-check",help="Check world-space skeleton or physics telemetry from a renderer.")
    rig.add_argument("telemetry",type=Path)
    rig.add_argument("--out",type=Path,required=True)
    rig.add_argument("--json",action="store_true")
    audio=sub.add_parser("audio-check",help="Measure decoded audio peaks, RMS, silence and near-full-scale bursts.")
    audio.add_argument("media",type=Path)
    audio.add_argument("--contract",required=True,type=Path)
    audio.add_argument("--out",required=True,type=Path)
    audio.add_argument("--json",action="store_true")
    project=sub.add_parser("project-check",help="Run visual, audio and rig checks from one local project manifest.")
    project.add_argument("manifest",type=Path)
    project.add_argument("--root",type=Path)
    project.add_argument("--out",required=True,type=Path)
    project.add_argument("--json",action="store_true")
    delta=sub.add_parser("project-compare",help="Compare two QA projects while flagging changed or removed rules.")
    delta.add_argument("baseline_project",type=Path)
    delta.add_argument("candidate_project",type=Path)
    delta.add_argument("--out",required=True,type=Path)
    delta.add_argument("--json",action="store_true")
    perf=sub.add_parser("performance-check",help="Check framing and face/lip landmarks exported by the renderer.")
    perf.add_argument("trace",type=Path)
    perf.add_argument("--out",required=True,type=Path)
    perf.add_argument("--json",action="store_true")
    brief=sub.add_parser("brief-check",help="Check literal prompt requirements against media and timestamped evidence.")
    brief.add_argument("media",type=Path)
    brief.add_argument("--brief",required=True,type=Path)
    brief.add_argument("--trace",type=Path)
    brief.add_argument("--root",type=Path,help="Evidence paths resolve under this directory. Default: brief directory.")
    brief.add_argument("--out",required=True,type=Path)
    brief.add_argument("--json",action="store_true")
    quality=sub.add_parser("quality-check",help="Measure pixel fidelity against the matching master.")
    quality.add_argument("master",type=Path);quality.add_argument("candidate",type=Path)
    quality.add_argument("--contract",required=True,type=Path)
    quality.add_argument("--out",required=True,type=Path);quality.add_argument("--json",action="store_true")
    release=sub.add_parser("release-check",help="Run one local release gate and seal input and report digests.")
    release.add_argument("manifest",type=Path);release.add_argument("--root",type=Path)
    release.add_argument("--out",required=True,type=Path);release.add_argument("--json",action="store_true")
    verify=sub.add_parser("release-verify",help="Verify the original export and report bytes against a ready receipt.")
    verify.add_argument("receipt",type=Path);verify.add_argument("--root",required=True,type=Path)
    verify.add_argument("--json",action="store_true")
    tx=sub.add_parser("text-check",help="Audit caption/overlay readability and propose reviewable fixes.")
    tx.add_argument("trace",type=Path);tx.add_argument("--out",required=True,type=Path);tx.add_argument("--json",action="store_true")
    an=sub.add_parser("anatomy-check",help="Check authored bilateral, proportion and signed bend rig constraints.")
    an.add_argument("trace",type=Path);an.add_argument("--out",required=True,type=Path);an.add_argument("--json",action="store_true")
    rf=sub.add_parser("reference-check",help="Compare authored frame selections to supplied local reference stills.")
    rf.add_argument("media",type=Path);rf.add_argument("--contract",type=Path,required=True)
    rf.add_argument("--sequence-fps",type=float);rf.add_argument("--root",type=Path);rf.add_argument("--out",type=Path,required=True);rf.add_argument("--json",action="store_true")
    ct=sub.add_parser("contact-check",help="Check planted contacts against moving props or support surfaces.")
    ct.add_argument("trace",type=Path);ct.add_argument("--out",required=True,type=Path);ct.add_argument("--json",action="store_true")
    prod=sub.add_parser("production-check",help="Run a vertical shot production gate with fresh project evidence.")
    prod.add_argument("plan",type=Path);prod.add_argument("--project",type=Path,required=True)
    prod.add_argument("--root",type=Path);prod.add_argument("--out",type=Path,required=True);prod.add_argument("--json",action="store_true")
    material=sub.add_parser("surface-detail",help="Add bounded procedural detail to explicit Blender material slots.")
    material.add_argument("scene",type=Path)
    material.add_argument("--plan",type=Path,required=True)
    material.add_argument("--out",type=Path,required=True)
    material.add_argument("--dry-run",action="store_true")
    material.add_argument("--json",action="store_true")
    pose=sub.add_parser("pose2d-check",help="Check authored 2D animation landmarks and write a timed retry queue.")
    pose.add_argument("trace",type=Path)
    pose.add_argument("--out",type=Path,required=True)
    pose.add_argument("--json",action="store_true")
    args=parser.parse_args(argv)
    try:
        if args.command=="pose2d-check":
            from .agent import save_json
            from .pose2d import pose2d_check,read_pose2d
            data=pose2d_check(read_pose2d(args.trace))
            args.out.mkdir(parents=True,exist_ok=False)
            save_json(args.out/"pose2d-result.json",data)
            print(json.dumps(data,allow_nan=False) if args.json else f"Decision: {data['decision']}; output: {args.out}")
            return data["exit_code"]
        if args.command=="surface-detail":
            from .surface import surface_detail
            result=surface_detail(args.scene,args.plan,args.out,dry=args.dry_run)
            print(json.dumps(result,allow_nan=False) if args.json else f"Decision: {result['decision']}; output: {args.out}")
            return result["exit_code"]
        if args.command in {"doctor","repair-media","visual-review","quickstart"}:
            if args.command=="doctor":
                from .doctor import doctor
                result=doctor()
                if not args.json:
                    for part,val in result["checks"].items():
                        print(f"{part}: {val['status']}"+("" if val["required"] else " (optional)"))
            elif args.command=="quickstart":
                from .quickstart import quickstart
                result=quickstart(args.out)
            elif args.command=="repair-media":
                from .media_repair import repair_media
                result=repair_media(args.video,args.out,canvas=args.canvas,peak=args.max_peak_dbfs,dry_run=args.dry_run)
            else:
                from .visual_review import visual_review
                result=visual_review(args.video,args.out,sequence_fps=args.sequence_fps)
            if args.json:
                print(json.dumps(result,allow_nan=False))
            else:
                print(f"Decision: {result['decision']}"+(f"; output: {args.out}" if hasattr(args,"out") else ""))
            return result.get("exit_code",0)
        if args.command in {"produce","motion-repair","text-repair","world-check","world-repair"}:
            from .agent import save_json
            if args.command=="produce":
                from .render import produce
                result=produce(args.scene,args.plan,args.out,dry=args.dry_run,world=args.world,soundtrack=args.soundtrack,audio_contract=args.audio_contract)
            elif args.command.startswith("world-"):
                from .motion_repair import read_motion
                from .world import world_check
                fixed,result=world_check(read_motion(args.trace),repair=args.command=="world-repair")
                args.out.mkdir(parents=True,exist_ok=False)
                if args.command=="world-repair":
                    save_json(args.out/"world-fixed.json",fixed)
                save_json(args.out/"world-result.json",result)
            elif args.command=="text-repair":
                from .textqa import read_text_trace, repair_text
                fixed,result=repair_text(read_text_trace(args.trace),apply_exact=args.apply_exact)
                args.out.mkdir(parents=True,exist_ok=False)
                save_json(args.out/"text-fixed.json",fixed)
                save_json(args.out/"text-result.json",result)
            else:
                from .motion_repair import read_motion, repair_motion
                fixed,result=repair_motion(read_motion(args.plan))
                args.out.mkdir(parents=True,exist_ok=False)
                save_json(args.out/"motion-fixed.json",fixed)
                save_json(args.out/"motion-result.json",result)
            print(json.dumps(result,allow_nan=False) if args.json else f"Decision: {result['decision']}; output: {args.out}")
            return result["exit_code"]
        if args.command=="production-check":
            from .brief import load
            from .agent import save_json
            from .project import read_project,run_project,scoped
            from .production import production_check
            plan=load(args.plan);root=args.root or args.project.resolve().parent
            if not isinstance(plan,dict) or not isinstance(plan.get("asset"),str):
                raise InputError("production plan must identify a project asset")
            media=next((a["media"] for a in read_project(args.project) if a["id"]==plan["asset"] and "media" in a),None)
            if media is None:raise InputError("production asset missing from project")
            result=run_project(args.project,root,args.out/"project")
            data=production_check(scoped(root.resolve(),media),plan,result)
            if result["exit_code"] and not data["exit_code"]:
                data["exit_code"]=result["exit_code"];data["decision"]=result["decision"]
            data["project_exit_code"]=result["exit_code"]
            save_json(args.out/"production-result.json",data)
            if args.json:print(json.dumps(data,ensure_ascii=False,allow_nan=False))
            else:
                for f in data["findings"]:print(f"[{f['status'].upper()}] {f['rule']}")
                print(f"Decision: {data['decision']}; reports: {args.out}")
            return data["exit_code"]
        if args.command in {"text-check","anatomy-check","reference-check","contact-check"}:
            from .agent import save_json
            if args.command=="contact-check":
                from .contact import contact_check,read_contact
                data=contact_check(read_contact(args.trace));args.out.mkdir(parents=True,exist_ok=False)
            elif args.command=="text-check":
                from .textqa import text_check,read_text_trace
                data=text_check(read_text_trace(args.trace));args.out.mkdir(parents=True,exist_ok=False)
            elif args.command=="anatomy-check":
                from .anatomy import anatomy_check,read_anatomy
                data=anatomy_check(read_anatomy(args.trace));args.out.mkdir(parents=True,exist_ok=False)
            else:
                from .reference import reference_check,read_reference
                data=reference_check(args.media,read_reference(args.contract),args.root or args.contract.resolve().parent,args.out,sequence_fps=args.sequence_fps)
            save_json(args.out/(args.command.split("-")[0]+"-result.json"),data)
            if args.json:print(json.dumps(data,ensure_ascii=False,allow_nan=False))
            else:
                for f in data["findings"]:print(f"[{f['status'].upper()}] {f['rule']}")
                print(f"Decision: {data['decision']}; reports: {args.out}")
            return data["exit_code"]
        if args.command in {"project-check","project-compare","audio-check"}:
            from .project import compare_projects, run_project
            from .agent import save_json
            from .rig import read_rig
            from .sound import evaluate_sound
            if args.command=="project-check":
                data=run_project(args.manifest,args.root or args.manifest.resolve().parent,args.out)
            elif args.command=="project-compare":
                data=compare_projects(args.baseline_project,args.baseline_project.resolve().parent,
                                      args.candidate_project,args.candidate_project.resolve().parent,args.out)
            else:
                data=evaluate_sound(args.media,read_rig(args.contract))
                args.out.mkdir(parents=True,exist_ok=False)
                save_json(args.out/"audio-result.json",data)
            if args.json:print(json.dumps(data,allow_nan=False))
            else:
                for f in data["findings"]:print(f"[{f.get('change',f.get('status','')).upper()}] {f.get('asset','')} {f['rule']}".strip())
                print(f"Decision: {data['decision']}; reports: {args.out}")
            return data["exit_code"]
        if args.command=="brief-check":
            from .brief import check_brief,load
            from .agent import save_json
            result=check_brief(args.media,load(args.brief),load(args.trace) if args.trace else None,args.root or args.brief.resolve().parent)
            args.out.mkdir(parents=True,exist_ok=False);save_json(args.out/"brief-result.json",result)
            if args.json:print(json.dumps(result,allow_nan=False,ensure_ascii=False))
            else:
                for f in result["findings"]:print(f"[{f['status'].upper()}] {f['rule']}: {f['message']}")
                print(f"Decision: {result['decision']}")
            return result["exit_code"]
        if args.command in {"quality-check","release-check","release-verify"}:
            from .brief import load
            from .agent import save_json
            from .quality import compare_quality
            from .release import run_release,verify_release
            if args.command=="quality-check":
                result=compare_quality(args.master,args.candidate,load(args.contract),args.out)
                save_json(args.out/"quality-result.json",result)
            elif args.command=="release-check":
                result=run_release(args.manifest,args.root or args.manifest.resolve().parent,args.out)
            else:result=verify_release(args.receipt,args.root)
            if args.json:print(json.dumps(result,allow_nan=False,ensure_ascii=False))
            else:print(f"Decision: {result['decision']}")
            return result["exit_code"]
        if args.command=="performance-check":
            from .performance import performance_check,read_performance
            from .agent import save_json
            result=performance_check(read_performance(args.trace))
            args.out.mkdir(parents=True,exist_ok=False)
            save_json(args.out/"performance-result.json",result)
            if args.json:print(json.dumps(result,allow_nan=False))
            else:
                for f in result["findings"]:print(f"[{f['status'].upper()}] {f['rule']}")
            return result["exit_code"]
        if args.command=="rig-check":
            from .rig import rig_check, read_rig
            from .agent import save_json
            result=rig_check(read_rig(args.telemetry))
            args.out.mkdir(parents=True,exist_ok=False)
            save_json(args.out/"rig-result.json",result)
            if args.json:print(json.dumps(result,allow_nan=False))
            else:
                for f in result["findings"]:print(f"[{f['status'].upper()}] {f['rule']}")
                print(f"Rig report: {args.out/'rig-result.json'}")
            return result["exit_code"]
        if args.command=="inspect":
            from .agent import inspect_video
            data=inspect_video(args.video,args.out,args.photos,args.sequence_fps)
            if args.json:print(json.dumps(data,ensure_ascii=False,allow_nan=False))
            else:print(f"Inspection: {args.out/'inspection.json'}")
            return 0
        if args.command=="mcp":
            from .mcp_server import run_mcp
            return run_mcp(args.root)
        if args.command=="studio":
            from .studio import launch
            return launch(args.video,args.baseline,read_contract(args.contract) if args.contract else None,args.port,args.no_open)
        from .shotlist import read_shotlist
        if args.command=="compile":
            print(json.dumps(read_shotlist(args.shot_list),indent=2,allow_nan=False))
            return 0
        cfg=read_shotlist(args.shot_list) if getattr(args,"shot_list",None) else read_contract(args.contract)
        if args.command=="compare":
            from .compare import save_comparison
            candidate_cfg=read_shotlist(args.candidate_shot_list) if args.candidate_shot_list else None
            decision=save_comparison(args.baseline,args.candidate,cfg,args.out,candidate_cfg,args.clips,args.sequence_fps,args.candidate_sequence_fps)
            if args.json:print(json.dumps(decision,ensure_ascii=False,allow_nan=False))
            else:
                for rule in decision["rules"]:print(f"[{rule['change'].upper()}] {rule['rule']}")
                print(f"Comparison: {args.out/'compare.json'}")
            return decision["comparison_exit_code"]
        if args.command=="validate":
            print(f"OK: {len(cfg['rules'])} rule(s), contract v{cfg['version']}")
            return 0
        if args.hash_input and args.video.is_dir():
            raise InputError("--hash-input does not hash directories; manifest each frame separately")
        r=analyze(args.video,cfg,args.out,args.sequence_fps)
        from .agent import agent_report
        clip_summary=None
        if args.clips:
            from .evidence import add_clips
            clip_summary=add_clips(args.video,r,args.out)
        result=agent_report(r,cfg,args.out,args.video,args.hash_input,clip_summary)
        if args.json:
            print(json.dumps(result,ensure_ascii=False,allow_nan=False))
            return r.exit_code
        for f in r.findings:
            when=f" ({f.start:.3f}s–{f.end:.3f}s)" if f.start is not None and f.end is not None else ""
            print(f"[{f.status.upper():12}] {f.rule}{when}: {f.message}")
        print(f"Evidence report: {args.out/'report.html'}")
        return r.exit_code
    except (InputError, OSError) as e:
        if getattr(args,"json",False):
            print(json.dumps({"schema":1,"decision":"needs_review","exit_code":2,"error":str(e)},ensure_ascii=False))
        else:print(f"frameclause: {e}",file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
