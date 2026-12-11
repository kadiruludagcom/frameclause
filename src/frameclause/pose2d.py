"""Timestamped 2D movement acceptance with conservative evidence provenance."""
from __future__ import annotations

import json
from math import hypot, isfinite
from pathlib import Path
import re

from .core import InputError

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
RULES = {
    "plant_drift": ("point","anchor","max_px"),
    "limb_length": ("a","b","rest_px","max_fraction"),
    "joint_bend": ("a","joint","b","side","min_sine"),
    "jump": ("point","max_px_s"),
}
GUIDANCE = {
    "plant_drift": "Keep the named point fixed relative to its support for the marked contact; preserve the lift and landing outside it.",
    "limb_length": "Keep the segment length consistent in this view; preserve intentional perspective and foreshortening outside the marked window.",
    "joint_bend": "Correct the bend direction at the named joint. Preserve left and right identity and keep the adjacent segments connected.",
    "jump": "Smooth the discontinuity across these frames without moving the camera or smoothing over a deliberate cut.",
}

def _num(x, lo, hi, what):
    if type(x) not in (int,float) or not lo <= x <= hi or not isfinite(x):
        raise InputError(f"Invalid {what}; expected {lo}–{hi}.")
    return float(x)

def _name(x):
    if not isinstance(x,str) or not NAME.fullmatch(x):
        raise InputError("Use short ASCII IDs for tracks, points and rules.")
    return x

def read_pose2d(path:Path):
    if path.stat().st_size > 4*1024*1024:
        raise InputError("2D trace exceeds 4 MiB.")
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError, RecursionError):
        raise InputError("Invalid 2D trace JSON.") from None
    return data

def _trace(data):
    if not isinstance(data,dict) or set(data)!={"version","source","space","tracks","rules"} or type(data["version"]) is not int or data["version"]!=1:
        raise InputError("Expected a version-1 2D trace with source, space, tracks and rules.")
    if data["source"] not in ("renderer","verified_annotation","model_estimate") or data["space"] not in ("scene_px","image_px"):
        raise InputError("Choose declared evidence provenance and planar scene_px or image_px coordinates.")
    tracks=data["tracks"]
    if not isinstance(tracks,dict) or not 1<=len(tracks)<=16:
        raise InputError("Provide 1–16 tracks.")
    clean={}
    for track, samples in tracks.items():
        _name(track)
        if not isinstance(samples,list) or not 2<=len(samples)<=1500:
            raise InputError("Provide 2–1500 ordered samples per track.")
        last=-1.
        fed=[]
        for s in samples:
            if not isinstance(s,dict) or set(s)!={"time","points"} or not isinstance(s["points"],dict) or len(s["points"])>48:
                raise InputError("Each sample must contain time and at most 48 points.")
            t=_num(s["time"],0.,300.,"time")
            if t<=last: raise InputError("Sample times must strictly increase.")
            last=t; ps={}
            for k,v in s["points"].items():
                _name(k)
                if not isinstance(v,list) or len(v)!=2: raise InputError("Each point must be [x,y]; omit invisible points.")
                ps[k]=tuple(_num(q,-16384,16384,"coordinate") for q in v)
            fed.append((t,ps))
        clean[track]=fed
    rows=data["rules"]
    if not isinstance(rows,list) or not 1<=len(rows)<=48:
        raise InputError("Provide 1–48 2D rules.")
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("type"),str) or row["type"] not in RULES:
            raise InputError("Unknown 2D rule type.")
        typ=row["type"]
        if set(row)!={"id","track","type","start","end","max_gap_s",*RULES[typ]}:
            raise InputError(f"Unexpected fields for {typ}.")
        rid=_name(row["id"]); track=_name(row["track"])
        if rid in seen or track not in clean: raise InputError("Rule IDs must be unique and refer to an existing track.")
        seen.add(rid)
        start=_num(row["start"],0,300,"start"); end=_num(row["end"],0,300,"end")
        if not start<end: raise InputError("Rule end must be after start.")
        _num(row["max_gap_s"],.005,1.,"max_gap_s")
        keys={"plant_drift":["point","anchor"],"limb_length":["a","b"],"joint_bend":["a","joint","b"],"jump":["point"]}[typ]
        for k in keys: _name(row[k])
        if len({row[k] for k in keys})!=len(keys): raise InputError("Landmarks used by a rule must be distinct.")
        if typ=="plant_drift": _num(row["max_px"],.1,3000.,"max_px")
        if typ=="jump": _num(row["max_px_s"],.1,100000.,"max_px_s")
        if typ=="limb_length":
            _num(row["rest_px"],.1,6000.,"rest_px")
            _num(row["max_fraction"],.005,2.,"max_fraction")
        if typ=="joint_bend":
            if row["side"] not in ("clockwise","counterclockwise"):
                raise InputError("Choose a joint side in x-right, y-down coordinates.")
            _num(row["min_sine"],.01,.95,"min_sine")
    return clean,rows

def _windows(bad,gap):
    blocks=[]
    for t in bad:
        if not blocks or t-blocks[-1][1]>gap+1e-7:
            blocks.append([t,t])
        else: blocks[-1][1]=t
    return [{"start_s":round(a,6),"end_s":round(b,6)} for a,b in blocks]

def pose2d_check(data):
    tracks,rows=_trace(data)
    findings=[]
    for row in rows:
        typ=row["type"]; start,end,gap=[row[x] for x in ("start","end","max_gap_s")]
        fields={"plant_drift":("point","anchor"),"limb_length":("a","b"),"joint_bend":("a","joint","b"),"jump":("point",)}[typ]
        samples=[(t,[p[row[k]] for k in fields]) for t,p in tracks[row["track"]]
                 if start-1e-7<=t<=end+1e-7 and all(row[k] in p for k in fields)]
        ts=[t for t,_ in samples]
        enough=len(ts)>=3 and max([ts[0]-start,end-ts[-1]]+[b-a for a,b in zip(ts,ts[1:])])<=gap+1e-7
        bad=[]; worst=None; previous=None; origin=None; ambiguous=0
        for t,points in samples:
            if typ=="plant_drift":
                a,b=points; val=(a[0]-b[0],a[1]-b[1])
                if origin is None: origin=val
                error=hypot(val[0]-origin[0],val[1]-origin[1]); limit=row["max_px"]
            elif typ=="limb_length":
                a,b=points
                error=abs(hypot(a[0]-b[0],a[1]-b[1])/row["rest_px"]-1);limit=row["max_fraction"]
            elif typ=="jump":
                pt=points[0]; past=previous;previous=(t,pt)
                if past is None or t-past[0]>gap+1e-7: continue
                error=hypot(pt[0]-past[1][0],pt[1]-past[1][1])/(t-past[0]);limit=row["max_px_s"]
            else:
                a,j,b=points
                ux,uy=j[0]-a[0],j[1]-a[1]; vx,vy=b[0]-j[0],b[1]-j[1]
                denom=hypot(ux,uy)*hypot(vx,vy)
                if denom<1e-6: ambiguous+=1;continue
                sine=(ux*vy-uy*vx)/denom
                if abs(sine)<row["min_sine"]: ambiguous+=1;continue
                error=-sine*(1 if row["side"]=="clockwise" else -1);limit=0.
            if worst is None or error>worst[0]: worst=(error,t)
            if error>limit+1e-7: bad.append(t)
        estimate=data["source"]=="model_estimate"
        status=("suspected" if estimate else "fail") if bad else (
            "needs_review" if estimate or not enough or worst is None or ambiguous else "pass")
        findings.append(dict(id=row["id"],track=row["track"],type=typ,status=status,
            points={k:row[k] for k in fields},coverage_complete=enough,evaluated_samples=len(ts),ambiguous_samples=ambiguous,
            worst=None if worst is None else {"value":round(worst[0],5),"time_s":round(worst[1],6)},
            intervals=_windows(bad,gap),repair_hint=GUIDANCE[typ] if bad else None))
    exit_code=1 if any(f["status"]=="fail" for f in findings) else (0 if all(f["status"]=="pass" for f in findings) else 2)
    return dict(schema=1,decision={0:"pass",1:"fail",2:"needs_review"}[exit_code],exit_code=exit_code,
                source=data["source"],space=data["space"],findings=findings,
                retry_queue=[{"track":f["track"],"rule":f["id"],"status":f["status"],"points":f["points"],
                              "intervals":f["intervals"],"instruction":f["repair_hint"]} for f in findings if f["intervals"]],
                notes=["Authored samples only; no tracking, video generation or mesh edits.",
                       "Model estimates are suggestions and never certify a pass.",
                       "Exclude cuts, perspective changes and intentional holds from rules."])
