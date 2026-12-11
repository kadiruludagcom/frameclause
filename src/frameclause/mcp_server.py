"""FrameClause's local, opt-in MCP stdio bridge."""
from __future__ import annotations

import re
import threading
from typing import Any
from pathlib import Path, PureWindowsPath
from uuid import uuid4

from .agent import agent_report, inspect_video
from .compare import save_comparison
from .core import InputError, analyze, probe, validate
from .shotlist import compile_shotlist

SAFE_IMAGE=re.compile(r"(?:quality-[0-9]{2}|[A-Za-z0-9][A-Za-z0-9_-]{0,60}-comparison|contact-sheet|rule-[0-9]{2}-(?:[0-9]{2}-(?:start|end)|drift))\.png\Z")
MCP_MAX_DURATION=600


class Workspace:
    def __init__(self, root:Path):
        self.root=root.resolve()
        if not self.root.is_dir():
            raise InputError("MCP --root must be an existing directory")
        self.base=self.root/".frameclause"/"runs"
        self.lock=threading.BoundedSemaphore(1)
        self.issued:set[str]=set()

    def resolve(self,path:str) -> Path:
        relative=Path(path)
        if (not path or len(path)>1000 or relative.is_absolute() or PureWindowsPath(path).drive
            or path.startswith(("\\","/")) or ".." in relative.parts or ".." in PureWindowsPath(path).parts):
            raise InputError("Use a relative workspace path; parent traversal is not accepted.")
        try:
            p=(self.root/relative).resolve()
            p.relative_to(self.root)
        except (OSError,RuntimeError,ValueError):
            raise InputError("The path must stay inside the configured workspace.") from None
        return p

    def source(self,path:str,sequence_fps:float|None=None) -> Path:
        p=self.resolve(path)
        if not (p.is_file() or p.is_dir()):raise InputError("Select an existing local media input inside the workspace.")
        meta=probe(p,sequence_fps)
        if meta.duration>MCP_MAX_DURATION:
            raise InputError("The MCP server accepts videos up to ten minutes. Use the CLI for longer exports.")
        return p

    def output(self) -> Path:
        if any(p.is_symlink() for p in (self.base,self.base.parent)):
            raise InputError("FrameClause output directories must not be symlinks.")
        path=self.resolve(".frameclause/runs/"+uuid4().hex)
        self.issued.add(path.name)
        return path

    def relative(self,path:Path) -> str:
        return path.relative_to(self.root).as_posix()

    def evidence(self,path:str) -> Path:
        p=self.resolve(path)
        try:
            rel=p.relative_to(self.base)
        except ValueError:
            raise InputError("Only generated evidence images can be read.") from None
        if (len(rel.parts) not in (2,3,4,5) or rel.parts[0] not in self.issued or
                (len(rel.parts)==3 and rel.parts[1] not in {"baseline","candidate"}) or
                (len(rel.parts)==4 and (rel.parts[1]!="quality" or not p.name.startswith("quality-"))) or
                (len(rel.parts)==5 and (rel.parts[1]!="assets" or rel.parts[3] not in {"visual","reference"})) or
                not SAFE_IMAGE.fullmatch(p.name) or not p.is_file() or p.stat().st_size>6*1024**2):
            raise InputError("No matching evidence image from this MCP session.")
        if not p.read_bytes()[:8]==b"\x89PNG\r\n\x1a\n":
            raise InputError("The evidence file is not a PNG.")
        return p


def run_mcp(root:Path) -> int:
    try:
        from mcp.server.fastmcp import FastMCP,Image
        from mcp.types import ToolAnnotations
    except ImportError:
        raise InputError("Install the MCP extra: python -m pip install '.[mcp]'") from None
    ws=Workspace(root)
    server=FastMCP("FrameClause",instructions=(
        "Local media QA. Use frameclause_inspect to obtain shot boundaries and a contact sheet; "
        "read that image for normalized rectangle coordinates, or compile a structured shot list, then run the contract. "
        "Never assume a low-motion result proves a particular person or action. An inconclusive result needs review."
    ))
    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=False)
    artifacts=ToolAnnotations(readOnlyHint=False,destructiveHint=False,idempotentHint=False,openWorldHint=False)

    @server.tool(name="frameclause_world_check",annotations=artifacts,structured_output=True)
    def world_check_tool(trace:str,repair:bool=False) -> dict[str, Any]:
        """Evaluate local world samples; repair=True writes a draft trace, never edits the input."""
        from .agent import save_json
        from .motion_repair import read_motion
        from .world import world_check
        with ws.lock:
            fixed,result=world_check(read_motion(ws.resolve(trace)),repair=repair)
            out=ws.output()
            out.mkdir(parents=True,exist_ok=False)
            save_json(out/"world-result.json",result)
            if repair:
                save_json(out/"world-fixed.json",fixed)
            return {**result,"output":ws.relative(out)}

    @server.tool(name="frameclause_motion_repair",annotations=artifacts,structured_output=True)
    def motion_repair_tool(plan:dict) -> dict[str, Any]:
        """Check and repair declared motion tracks. Does not open Blender or overwrite a source."""
        from .agent import save_json
        from .motion_repair import repair_motion
        with ws.lock:
            fixed,result=repair_motion(plan)
            out=ws.output()
            out.mkdir(parents=True,exist_ok=False)
            save_json(out/"motion-fixed.json",fixed)
            save_json(out/"motion-result.json",result)
            return {**result,"motion_fixed":ws.relative(out/"motion-fixed.json")}

    @server.tool(name="frameclause_inspect",annotations=artifacts,structured_output=True)
    def inspect_tool(video:str,photos:int=8,sequence_fps:float|None=None) -> dict[str, Any]:
        """Inspect one workspace-relative MP4/MOV/MKV/WebM/AVI, returning a contact sheet and estimated shot cuts. Writes only a new FrameClause run."""
        with ws.lock:
            v=ws.source(video,sequence_fps);out=ws.output();result=inspect_video(v,out,photos,sequence_fps)
            return {**result,"output":ws.relative(out),"contact_sheet":ws.relative(out/"contact-sheet.png"),
                    "seed_contract":ws.relative(out/"seed-contract.json")}

    @server.tool(name="frameclause_validate",annotations=read,structured_output=True)
    def validate_tool(contract:dict) -> dict[str, Any]:
        """Validate a FrameClause v1 contract object without reading a video or writing reports."""
        d=validate(contract)
        return {"schema":1,"valid":True,"rule_count":len(d["rules"]),"contract":d}

    @server.tool(name="frameclause_compile",annotations=read,structured_output=True)
    def compile_tool(shot_list:dict) -> dict[str, Any]:
        """Convert shot intent: delivery, shot timing, normalized subject regions, move/hold, and optional black check. No video or mouse needed."""
        return {"schema":1,"contract":compile_shotlist(shot_list)}

    @server.tool(name="frameclause_check",annotations=artifacts,structured_output=True)
    def check_tool(video:str,contract:dict,hash_input:bool=False,clips:bool=False,sequence_fps:float|None=None) -> dict[str, Any]:
        """Run explicit format, expected-motion, and camera rules on a local video. Returns machine-readable findings and an evidence directory, not a score."""
        with ws.lock:
            cfg=validate(contract);v=ws.source(video,sequence_fps);out=ws.output()
            if hash_input and v.is_dir(): raise InputError("Directory hashing is not supported.")
            report=analyze(v,cfg,out,sequence_fps)
            clip_summary=None
            if clips:
                from .evidence import add_clips
                clip_summary=add_clips(v,report,out)
            data=agent_report(report,cfg,out,v,hash_input,clip_summary)
            return {**data,"output":ws.relative(out),"report":ws.relative(out/"report.json"),"evidence_base":ws.relative(out)}

    @server.tool(name="frameclause_compare",annotations=artifacts,structured_output=True)
    def compare_tool(baseline:str,candidate:str,contract:dict,candidate_contract:dict|None=None,clips:bool=False,sequence_fps:float|None=None,candidate_sequence_fps:float|None=None) -> dict[str, Any]:
        """Apply the same rules to two local exports; report fixed, regressed, still-failing, unchanged, or inconclusive rules."""
        with ws.lock:
            cfg=validate(contract);a=ws.source(baseline,sequence_fps);b=ws.source(candidate,candidate_sequence_fps);out=ws.output()
            result=save_comparison(a,b,cfg,out,candidate_contract,clips,sequence_fps,candidate_sequence_fps)
            return {**result,"output":ws.relative(out),"report":ws.relative(out/"compare.json")}

    @server.tool(name="frameclause_rig_check",annotations=artifacts,structured_output=True)
    def rig_tool(telemetry:str) -> dict[str,Any]:
        """Check a local renderer-exported JSON skeleton / physics trace. Does not run projects or infer physics from pixels."""
        from .rig import read_rig, rig_check
        from .agent import save_json
        with ws.lock:
            p=ws.resolve(telemetry)
            if p.suffix.lower()!=".json" or not p.is_file(): raise InputError("Rig telemetry must be a local .json file.")
            result=rig_check(read_rig(p));out=ws.output()
            out.mkdir(parents=True,exist_ok=False)
            save_json(out/"rig-result.json",result)
            return {**result,"report":ws.relative(out/"rig-result.json")}

    @server.tool(name="frameclause_project_check",annotations=artifacts,structured_output=True)
    def project_tool(manifest:str) -> dict[str,Any]:
        """Check a local project manifest with workspace-relative assets; never executes project source."""
        from .project import run_project
        with ws.lock:
            path=ws.resolve(manifest)
            if path.suffix.lower()!=".json" or not path.is_file(): raise InputError("Project manifest must be a local .json file.")
            out=ws.output()
            result=run_project(path,ws.root,out,limit=600)
            return {**result,"report":ws.relative(out/"project-result.json")}

    @server.tool(name="frameclause_audio_check",annotations=artifacts,structured_output=True)
    def audio_tool(video:str,contract:dict) -> dict[str,Any]:
        """Check decoded PCM levels and sustained silence; metrics are not LUFS or true peak."""
        from .sound import evaluate_sound
        from .agent import save_json
        with ws.lock:
            target=ws.resolve(video);result=evaluate_sound(target,contract,max_media_duration=MCP_MAX_DURATION);out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"audio-result.json",result)
            return {**result,"report":ws.relative(out/"audio-result.json")}

    @server.tool(name="frameclause_performance_check",annotations=artifacts,structured_output=True)
    def performance_tool(trace:str) -> dict[str,Any]:
        """Check camera-framing/landmark trace JSON (not speech recognition or face detection)."""
        from .performance import performance_check,read_performance
        from .agent import save_json
        with ws.lock:
            p=ws.resolve(trace)
            if p.suffix.lower()!=".json" or not p.is_file(): raise InputError("Trace must be a local JSON file.")
            result=performance_check(read_performance(p));out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"performance-result.json",result)
            return {**result,"report":ws.relative(out/"performance-result.json")}

    @server.tool(name="frameclause_brief_check",annotations=artifacts,structured_output=True)
    def brief_tool(media:str,brief:str,trace:str|None=None) -> dict[str,Any]:
        """Evaluate a local prompt brief and optional evidence-bound trace. Unverified meaning is not passed."""
        from .brief import check_brief,load
        from .agent import save_json
        with ws.lock:
            source=ws.resolve(media);b=ws.resolve(brief);t=ws.resolve(trace) if trace else None
            result=check_brief(source,load(b),load(t) if t else None,ws.root,max_duration=MCP_MAX_DURATION)
            out=ws.output();out.mkdir(parents=True,exist_ok=False)
            save_json(out/"brief-result.json",result)
            return {**result,"report":ws.relative(out/"brief-result.json")}
    @server.tool(name="frameclause_quality_check",annotations=artifacts,structured_output=True)
    def quality_tool(master:str,candidate:str,contract:dict) -> dict[str,Any]:
        """Measure luma fidelity and temporal residual against an aligned master; no aesthetic score."""
        from .quality import compare_quality
        from .agent import save_json
        with ws.lock:
            a=ws.source(master);b=ws.source(candidate);out=ws.output()
            result=compare_quality(a,b,contract,out);save_json(out/"quality-result.json",result)
            return {**result,"report":ws.relative(out/"quality-result.json")}

    @server.tool(name="frameclause_release_check",annotations=artifacts,structured_output=True)
    def release_tool(manifest:str) -> dict[str,Any]:
        """Execute a bounded local QA gate. Do not publish, and never treat missing evidence as passing."""
        from .release import run_release
        with ws.lock:
            p=ws.resolve(manifest);out=ws.output()
            result=run_release(p,ws.root,out,limit=MCP_MAX_DURATION)
            return {**result,"receipt":ws.relative(out/"release-receipt.json"),"repair_queue":ws.relative(out/"repair-queue.json")}
    @server.tool(name="frameclause_text_check",annotations=artifacts,structured_output=True)
    def text_tool(trace:str) -> dict[str,Any]:
        """Check local caption/overlay readability and propose changes without rewriting source."""
        from .textqa import read_text_trace,text_check
        from .agent import save_json
        with ws.lock:
            data=text_check(read_text_trace(ws.resolve(trace)));out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"text-result.json",data)
            return {**data,"report":ws.relative(out/"text-result.json")}

    @server.tool(name="frameclause_anatomy_check",annotations=artifacts,structured_output=True)
    def anatomy_tool(trace:str) -> dict[str,Any]:
        """Check a local authored 3D rig trace; does not infer anatomy from pixels."""
        from .anatomy import read_anatomy,anatomy_check
        from .agent import save_json
        with ws.lock:
            data=anatomy_check(read_anatomy(ws.resolve(trace)));out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"anatomy-result.json",data)
            return {**data,"report":ws.relative(out/"anatomy-result.json")}

    @server.tool(name="frameclause_reference_check",annotations=artifacts,structured_output=True)
    def reference_tool(media:str,contract:str,sequence_fps:float|None=None) -> dict[str,Any]:
        """Check timestamped authored reference crops against video; no identity/style scoring."""
        from .reference import reference_check,read_reference
        from .agent import save_json
        with ws.lock:
            target=ws.source(media,sequence_fps);path=ws.resolve(contract);out=ws.output()
            data=reference_check(target,read_reference(path),ws.root,out,sequence_fps=sequence_fps)
            save_json(out/"reference-result.json",data)
            return {**data,"report":ws.relative(out/"reference-result.json")}

    @server.tool(name="frameclause_contact_check",annotations=artifacts,structured_output=True)
    def contact_tool(trace:str) -> dict[str,Any]:
        """Check authored hand/foot contact in moving local frames; requires real rig telemetry."""
        from .contact import contact_check,read_contact
        from .agent import save_json
        with ws.lock:
            data=contact_check(read_contact(ws.resolve(trace)));out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"contact-result.json",data)
            return {**data,"report":ws.relative(out/"contact-result.json")}

    @server.tool(name="frameclause_pose2d_check",annotations=artifacts,structured_output=True)
    def pose2d_tool(trace:str) -> dict[str,Any]:
        """Check fixed-camera 2D landmarks. Model estimates can suggest fixes; only measured evidence can pass."""
        from .pose2d import pose2d_check,read_pose2d
        from .agent import save_json
        with ws.lock:
            data=pose2d_check(read_pose2d(ws.resolve(trace)));out=ws.output()
            out.mkdir(parents=True,exist_ok=False);save_json(out/"pose2d-result.json",data)
            return {**data,"report":ws.relative(out/"pose2d-result.json")}

    @server.tool(name="frameclause_read_image",annotations=read)
    def evidence_tool(path:str):
        """Read a generated contact sheet or highlighted PNG from the current MCP session as an image, not arbitrary project files."""
        return Image(path=str(ws.evidence(path)),format="png")

    server.run(transport="stdio")
    return 0
