"""Provide color evidence and inspection cues, not a model of taste."""
from __future__ import annotations
from html import escape
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from .agent import save_json
from .animation import sampled, source
from .core import InputError, VIDEO_DEMUXERS, probe, tool

SAMPLE_FPS=2
MAX_SECONDS=120


def visual_review(src:Path,out:Path,sequence_fps:float|None=None):
    animation=source(src,sequence_fps)
    meta=probe(src,sequence_fps,source=animation)
    if not .01<=meta.duration<=MAX_SECONDS or (animation is None and meta.duration<.5):
        raise InputError("Visual review accepts local video from 0.5 to 120 seconds, or timed GIF and PNG sequences up to 120 seconds.")
    out.mkdir(parents=True,exist_ok=False)
    w,h=240, min(426, max(64,round(240*meta.height/meta.width)))
    if animation is not None:
        frames=list(sampled(animation,w,h,SAMPLE_FPS,meta.duration,color=True))
        if not frames:
            raise InputError("No complete frames were available for review.")
    else:
        cmd=[tool("ffmpeg"),"-v","error","-nostdin","-xerror","-protocol_whitelist","file",
             "-format_whitelist",VIDEO_DEMUXERS,"-threads","2","-i",str(src.resolve()),"-map","0:V:0",
             "-an","-sn","-dn","-filter_threads","1","-vf",f"fps={SAMPLE_FPS},scale={w}:{h}:flags=area",
             "-frames:v",str(SAMPLE_FPS*MAX_SECONDS),"-threads:v","1","-pix_fmt","rgb24","-f","rawvideo","-"]
        try:
            raw=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,check=True,timeout=120).stdout
        except (OSError,subprocess.SubprocessError) as exc:
            raise InputError("Could not sample the clip for visual review.") from exc
        frame_bytes=w*h*3
        if not raw or len(raw)%frame_bytes:
            raise InputError("No complete frames were available for review.")
        frames=np.frombuffer(raw,np.uint8).reshape(-1,h,w,3)
    records=[]
    previous=None
    for i,pixels in enumerate(frames):
        y=(pixels[...,0]*.2126+pixels[...,1]*.7152+pixels[...,2]*.0722)
        low=float(np.mean(y<=14)); high=float(np.mean(y>=241))
        detail=float(np.mean(np.abs(np.diff(y,axis=0)))+np.mean(np.abs(np.diff(y,axis=1))))
        mean=float(y.mean())
        flags=[]
        if low>=.55:flags.append("mostly_dark")
        if high>=.45:flags.append("mostly_bright")
        if detail<1.6:flags.append("low_detail")
        if previous is not None and abs(previous-mean)>=42:flags.append("large_brightness_change")
        previous=mean
        records.append({"time_s":i/SAMPLE_FPS,"dark_fraction":round(low,3),"bright_fraction":round(high,3),
                        "detail_proxy":round(detail,3),"mean_luma":round(mean,2),"review_cues":flags})
    selected={round(j*(len(frames)-1)/7) for j in range(8)}
    for label in ("mostly_dark","mostly_bright","low_detail","large_brightness_change"):
        match=next((i for i,r in enumerate(records) if label in r["review_cues"]),None)
        if match is not None:
            selected.add(match)
    selected=sorted(selected)
    cellw,cellh=256,215
    sheet=Image.new("RGB",(cellw*3,cellh*((len(selected)+2)//3)),"#161b22")
    draw=ImageDraw.Draw(sheet)
    for k,i in enumerate(selected):
        x=k%3*cellw;y=k//3*cellh
        img=Image.fromarray(frames[i])
        img.thumbnail((236,165))
        sheet.paste(img,(x+(cellw-img.width)//2,y+5))
        draw.text((x+10,y+174),f"{records[i]['time_s']:.2f}s",fill="#e6edf3")
        cue=records[i]["review_cues"]
        if cue:draw.text((x+10,y+192),cue[0].replace("_"," "),fill="#e3b341")
    sheet.save(out/"visual-review.png",optimize=True)
    checks=[
        "Is the main subject easy to find and readable on a phone?",
        "Do cuts preserve the intended action, continuity, color and exposure?",
        "Do contact, weight, faces, hands and movement look plausible for the style?",
        "Do any design choices intentionally explain the sampled visual cues?",
    ]
    counts={c:sum(c in r["review_cues"] for r in records) for c in ("mostly_dark","mostly_bright","low_detail","large_brightness_change")}
    report=dict(schema=1,decision="editorial_review_required",analysis_completed=True,sample_fps=SAMPLE_FPS,
                evidence="visual-review.png",source_timing=meta.timing,overlay_free=True,review_checklist=checks,cue_counts=counts,
                samples=records,notes=["Pixel heuristics do not score beauty or realism.",
                        "A deliberate cut, dark scene, flash or simple drawing can trigger a cue.",
                        "The sample may miss brief events. Inspect the original around marked times."])
    save_json(out/"visual-review.json",report)
    rows=[]
    for r in records:
        if r["review_cues"]:
            rows.append(f"<li>{r['time_s']:.2f} s: {escape(', '.join(c.replace('_',' ') for c in r['review_cues']))}</li>")
    item=lambda v:"".join("<li>"+escape(x)+"</li>" for x in v)
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><title>FrameClause visual review</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{max-width:800px;margin:2rem auto;padding:0 1rem;font:16px system-ui;line-height:1.55}
img{max-width:100%;height:auto}</style><h1>Visual review</h1><p>Evidence for an editor or a vision-capable agent.
These are review cues, not an aesthetic score or an approval.</p><img src="visual-review.png" alt="Color frame samples with time labels">
'''
    (out/"visual-review.html").write_text(page+"<h2>Review questions</h2><ul>"+item(checks)+
        "</ul><h2>Timed cues</h2><ul>"+("".join(rows) or "<li>No cue exceeded the selected thresholds.</li>")+"</ul>",encoding="utf-8")
    return report
