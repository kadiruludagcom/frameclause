"""Deterministic input inspection for headless production agents."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .core import InputError, probe, stream_frames

INSPECTION_MAX_SECONDS=1800


def save_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def visual_difference(a:np.ndarray,b:np.ndarray) -> tuple[float,float]:
    delta=float(np.abs(a.astype(np.int16)-b.astype(np.int16)).mean()/255.)
    hist=lambda x:np.bincount((x//16).ravel(),minlength=16)/x.size
    divergence=float(np.abs(hist(a)-hist(b)).sum()*.5)
    return delta,divergence


def _sheet(frames:list[tuple[float,np.ndarray]],out:Path,width:int,height:int) -> None:
    cols=3 if width>=height else 4
    cols=min(cols,max(1,len(frames)))
    cellw,cellh=316,246
    rows=math.ceil(len(frames)/cols)
    img=Image.new("RGB",(cols*cellw+26,rows*cellh+61),"#151a21")
    dr=ImageDraw.Draw(img)
    font=ImageFont.load_default()
    dr.text((21,17),"FRAMECLAUSE  /  VIDEO INSPECTION",font=font,fill="#ccedb3")
    for i,(t,arr) in enumerate(frames):
        row,col=divmod(i,cols); x=13+col*cellw;y=46+row*cellh
        dr.rounded_rectangle((x,y,x+304,y+233),radius=10,fill="#222932",outline="#495361")
        thumb=Image.fromarray(arr).convert("RGB")
        # New canvas pixel ratio may have been clipped at decode, so restore the source aspect here.
        target=(276,max(1,round(276*height/width)))
        mx=min(1.,184/target[1])
        thumb=thumb.resize((max(1,round(target[0]*mx)),max(1,round(target[1]*mx))),Image.Resampling.LANCZOS)
        xx=x+(304-thumb.width)//2;yy=y+12+(184-thumb.height)//2
        img.paste(thumb,(xx,yy))
        tw,th=thumb.size
        # Sparse grid lets vision-capable agents read normalized coordinates without clicking.
        for p in (.25,.5,.75):
            gx=xx+round(tw*p);gy=yy+round(th*p)
            dr.line((gx,yy,gx,yy+th),fill="#95af92",width=1)
            dr.line((xx,gy,xx+tw,gy),fill="#95af92",width=1)
            dr.text((gx+1,yy+3),f"{p:g}",font=font,fill="#f1f5ee",stroke_width=1,stroke_fill="#29372c")
        dr.text((x+13,y+203),f"{t:06.2f} s   /   frame sample {i+1}",font=font,fill="#f0f4f8")
    img.save(out,format="PNG",optimize=True)


def inspect_video(video:Path,out:Path,photos:int=8,sequence_fps:float|None=None) -> dict[str,Any]:
    """Write a contact sheet and coarse, explicitly non-semantic cut candidates."""
    if type(photos) is not int or not 2<=photos<=16:
        raise InputError("photos must be an integer between 2 and 16")
    from .animation import source as open_source
    src=open_source(video,sequence_fps)
    meta=probe(video,sequence_fps,source=src)
    if meta.duration>INSPECTION_MAX_SECONDS:
        raise InputError("inspection is limited to 30 minutes; inspect a short export instead")
    out.mkdir(parents=True,exist_ok=False)
    import dataclasses
    fps=4; width=240;height=min(480,max(64,round(meta.height/meta.width*width)))
    expected=max(0,int(math.ceil(meta.duration*fps))-1)
    sample_at={round(expected*i/max(1,photos-1)) for i in range(photos)}
    prev=None;cuts=[];frames=[];last_i=-1
    for i,frame in enumerate(stream_frames(video,width,height,fps,meta.duration,source=src)):
        t=i/fps
        if i in sample_at:
            frames.append((t,frame));last_i=i
        if prev is not None:
            d,h=visual_difference(prev,frame)
            if d>=.23 or (d>=.14 and h>=.31):
                score=round(max(d,min(.99,.46*d+.54*h)),4)
                item={"time":round(t,3),"confidence_proxy":score}
                if cuts and t-cuts[-1]["time"]<=.50:
                    if score>cuts[-1]["confidence_proxy"]:cuts[-1]=item
                elif len(cuts)<120:cuts.append(item)
        prev=frame
    if prev is None:
        raise InputError("no decodable video frames")
    if i!=last_i and len(frames)<photos:
        frames.append((i/fps,prev))
    _sheet(frames,out/"contact-sheet.png",meta.width,meta.height)
    div=math.gcd(meta.width,meta.height)
    seed={"version":1,"sample_fps":8,"analysis_width":384,"rules":[{"id":"delivery-format","type":"format",
          "aspect":f"{meta.width//div}:{meta.height//div}","duration":round(meta.duration,3),"tolerance":.10,"audio":meta.audio}]}
    report={"schema":1,"video":dataclasses.asdict(meta),"name":video.name,"sample_fps":fps,"contact_sheet":"contact-sheet.png",
            "contact_sheet_times":[round(t,3) for t,_ in frames],"cut_candidates":cuts,
            "notes":["Timestamps are sampled estimates, not frame-accurate edit decisions.",
                     "Cuts are low-level change candidates; fast motion and fades can confuse them.",
                     "No subjects or actions were inferred. The requesting agent authors motion rules.",
                     "The seed mirrors observed delivery metadata. Change it to your actual acceptance requirements."],
            "seed_contract":"seed-contract.json"}
    save_json(out/"inspection.json",report);save_json(out/"seed-contract.json",seed)
    return report


def file_hash(p: Path) -> str:
    h=hashlib.sha256()
    with p.open("rb") as f:
        while block:=f.read(1024*1024):
            h.update(block)
    return h.hexdigest()


def agent_report(report,contract:dict[str,Any],out:Path,video:Path,hash_file:bool=False,clip_summary:dict|None=None) -> dict[str,Any]:
    from .cli import write_report
    write_report(report,out)
    failures=[f for f in report.export()["findings"] if f["status"]!="pass"]
    by_name={r["id"]:r for r in contract["rules"]}
    for f in failures:
        r=by_name.get(f["rule"],{})
        if f["kind"]=="motion":
            f["review_hint"]="Check the selected subject against the shot intent in this time window. Camera drift or subject exit can change the measurement."
        elif f["kind"]=="black":
            f["review_hint"]="Inspect the fade or blank interval. Exclude intentional black frames in the shot list."
        elif f["kind"] in {"loop","cadence"}:
            f["review_hint"]="Inspect loop endpoints or the source encoder frame delays."
        elif f["kind"]=="camera":
            f["review_hint"]="Check the static anchor and the camera instruction for this shot."
        else:
            f["review_hint"]="Check the editor/export settings against the delivery rules."
        f["contract_rule"]=r
    data={"schema":1,"decision":{0:"pass",1:"fail",2:"needs_review"}[report.exit_code],
          "exit_code":report.exit_code,"video":report.path,"report":"report.json",
          "evidence_base":".","findings":failures,
          "contract_sha256":hashlib.sha256(json.dumps(contract,sort_keys=True,separators=(",",":")).encode()).hexdigest()}
    if any(f["status"]=="fail" for f in failures):
        data["review_targets"]=[{"rule":f["rule"],"shot":f["rule"].rsplit("/",1)[0] if "/" in f["rule"] else None,
                                  "start":f["start"],"end":f["end"],"action":"review_export" if f["start"] is None else "review_interval"}
                                 for f in failures if f["status"]=="fail"]
    if hash_file:data["video_sha256"]=file_hash(video)
    if clip_summary is not None:data["clips"]=clip_summary
    save_json(out/"agent-result.json",data)
    return data
