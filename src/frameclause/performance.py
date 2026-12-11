"""Evaluate renderer-exported framing and facial landmarks; never infer speech from pixels."""
from __future__ import annotations

import json
import math
import numpy as np
from .core import InputError, allow, numeric

KINDS = {"framing","mouth_pose","blink","face_jitter"}
POINTS = {"mouth_top","mouth_bottom","mouth_left","mouth_right","left_eye_outer","left_eye_inner",
          "right_eye_outer","right_eye_inner","left_lid_top","left_lid_bottom","right_lid_top","right_lid_bottom","nose"}


def read_performance(path):
    try:
        if path.stat().st_size>16*1024**2:raise InputError("performance trace exceeds 16 MiB")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:raise InputError(f"cannot read performance trace: {exc}") from exc


def _name(v):
    if not isinstance(v,str) or not v.strip() or len(v)>80:raise InputError("invalid subject or rule ID")
    return v


def _point(obj,key):
    if key not in obj:return None
    l=obj[key]
    if not isinstance(l,list) or len(l)!=2:raise InputError(f"{key} needs [x,y]")
    return np.array([numeric(v,key,-100,100) for v in l])


def _dist(a,b):return float(np.linalg.norm(a-b))


def _open(points,top,bottom,left,right,scale,min_ref):
    items=[_point(points,k) for k in (top,bottom,left,right)]
    if any(x is None for x in items):return None
    a,b,c,d=[x*scale for x in items]
    ref=_dist(c,d)
    return None if ref<min_ref else _dist(a,b)/ref


def _intervals(times,fail):
    ix=np.flatnonzero(fail)
    if not len(ix):return []
    groups=np.split(ix,np.flatnonzero(np.diff(ix)>1)+1)
    return [{"start":round(float(times[k[0]]),6),"end":round(float(times[k[-1]]),6)} for k in groups[:128]]


def _run(r,t,samples,scale):
    kind=r.get("type")
    if not isinstance(kind,str) or kind not in KINDS:raise InputError("unknown performance rule type")
    extra={"framing":{"min_visible","min_height","edge_margin"},
           "mouth_pose":{"min_ratio","max_ratio","min_coverage","max_onset_lag_s","min_reference"},
           "blink":{"min_count","closed_ratio","open_ratio","min_duration_s","max_duration_s","min_reference"},
           "face_jitter":{"max_step","min_reference"}}[kind]
    allow({"id","type","subject","start","end","max_gap_s"}|extra,r,"performance rule")
    who=_name(r.get("subject"));name=_name(r.get("id"))
    start=numeric(r.get("start",float(t[0])),"start",0,3600)
    end=numeric(r.get("end",float(t[-1])),"end",0,3600)
    if end<=start:raise InputError("performance rule end must follow start")
    if kind=="mouth_pose" and not {"start","end"}<=r.keys():raise InputError("mouth_pose requires a cue window")
    gap=numeric(r.get("max_gap_s",.11),"max_gap_s",.001,5)
    mask=(t>=start-1e-6)&(t<=end+1e-6); ts=t[mask]
    row={"rule":name,"kind":kind,"subject":who,"window_start":start,"window_end":end}
    def undecided(message):return {**row,"status":"inconclusive","severity":"warning","message":message,"intervals":[]}
    if len(ts)<3 or max(ts[0]-start,end-ts[-1],np.diff(ts).max(initial=0))>gap+1e-6:
        return undecided("Incomplete or undersampled cue window.")
    values=[];min_ref=numeric(r.get("min_reference",.005),"min_reference",.0001,1)
    for idx in np.flatnonzero(mask):
        sample=samples[idx]
        if kind=="framing":
            rect=sample.get("subjects",{}).get(who)
            if rect is None:return undecided("Projected subject is unavailable; near-plane crossings require review.")
            if not isinstance(rect,list) or len(rect)!=4:raise InputError("projected rectangle requires [x,y,width,height]")
            x,y,w,h=[numeric(v,"rectangle",-100,100) for v in rect]
            if w<=0 or h<=0:raise InputError("rectangle width and height must be positive")
            edge=numeric(r.get("edge_margin",0),"edge_margin",0,.45)
            vis=max(0,min(1-edge,x+w)-max(edge,x))*max(0,min(1-edge,y+h)-max(edge,y))/(w*h)
            values.append((vis,h))
            continue
        face=sample.get("faces",{}).get(who)
        if not isinstance(face,dict):return undecided("Face landmarks unavailable; motion in the image is not a substitute.")
        allow(POINTS,face,"face landmarks")
        if kind=="mouth_pose":
            val=_open(face,"mouth_top","mouth_bottom","mouth_left","mouth_right",scale,min_ref)
        elif kind=="blink":
            eyes=[_open(face,f"{side}_lid_top",f"{side}_lid_bottom",f"{side}_eye_outer",f"{side}_eye_inner",scale,min_ref) for side in ("left","right")]
            val=None if any(v is None for v in eyes) else max(eyes) # both eyes must close
        else:
            parts=[_point(face,k) for k in ("left_eye_inner","right_eye_inner","nose")]
            val=None
            if all(x is not None for x in parts):
                l,rr,nose=[x*scale for x in parts];dist=_dist(l,rr)
                if dist>=min_ref:val=(nose-(l+rr)/2)/dist
        if val is None:return undecided("Landmarks are missing or too small for the configured scale.")
        values.append(val)
    v=np.asarray(values);metrics={};evidence=[]
    if kind=="framing":
        min_visible=numeric(r.get("min_visible",.95),"min_visible",0,1)
        min_height=numeric(r.get("min_height",.05),"min_height",0,1)
        bad=(v[:,0]<min_visible-1e-9)|(v[:,1]<min_height-1e-9)
        metrics={"minimum_visible_fraction":round(float(v[:,0].min()),6),"minimum_projected_height":round(float(v[:,1].min()),6),
                 "samples_outside_target":int(bad.sum())}
        evidence=_intervals(ts,bad)
        failed=bool(evidence)
    elif kind=="mouth_pose":
        lo=numeric(r.get("min_ratio",0),"min_ratio",0,4)
        hi=numeric(r.get("max_ratio",4),"max_ratio",0,4)
        if lo>hi:raise InputError("min_ratio may not exceed max_ratio")
        good=(v>=lo-1e-9)&(v<=hi+1e-9)
        lag=float(ts[np.argmax(good)]-start) if good.any() else None
        coverage=float(good.mean())
        max_lag=numeric(r.get("max_onset_lag_s",.12),"max_onset_lag_s",0,3)
        min_coverage=numeric(r.get("min_coverage",.75),"min_coverage",0,1)
        failed=coverage<min_coverage or lag is None or lag>max_lag+1e-9
        metrics={"matching_fraction":round(coverage,6),"first_match_delay_s":round(lag,6) if lag is not None else None,
                 "minimum_ratio":round(float(v.min()),6),"maximum_ratio":round(float(v.max()),6)}
        evidence=_intervals(ts,~good) if failed else []
    elif kind=="blink":
        closed=numeric(r.get("closed_ratio",.12),"closed_ratio",0,2)
        opened=numeric(r.get("open_ratio",.22),"open_ratio",0,2)
        lo=numeric(r.get("min_duration_s",.045),"min_duration_s",.01,2)
        hi=numeric(r.get("max_duration_s",.40),"max_duration_s",.01,3)
        count=r.get("min_count",1)
        if type(count) is not int or not 0<=count<=100 or closed>=opened or lo>hi:raise InputError("invalid blink settings")
        events=[]; began=None; was_open=False
        for at,op in zip(ts,v):
            if began is not None and op>=opened:
                if lo<=at-began+1e-9<=hi+1e-9:events.append({"start":round(float(began),6),"end":round(float(at),6)})
                began=None
            if op>=opened:was_open=True
            elif op<=closed and began is None and was_open:
                began=at;was_open=False
        failed=len(events)<count
        metrics={"complete_blinks":len(events),"required":count}
        evidence=events[:128]
    else:
        step=np.r_[0.,np.linalg.norm(np.diff(v,axis=0),axis=1)]
        limit=numeric(r.get("max_step",.15),"max_step",.001,2)
        bad=step>limit+1e-9
        failed=bool(bad.any());metrics={"max_normalized_step":round(float(step.max()),6),"limit":limit}
        evidence=_intervals(ts,bad)
    return {**row,"status":"fail" if failed else "pass","severity":"error" if failed else None,
            "metrics":metrics,"intervals":evidence}


def performance_check(doc):
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc["version"]!=1:
        raise InputError("performance trace requires version 1")
    allow({"version","samples","rules","aspect"},doc,"performance trace")
    aspect=numeric(doc.get("aspect",1),"width/height aspect",.1,10)
    scale=np.array([aspect,1.])
    s=doc.get("samples");rules=doc.get("rules")
    if not isinstance(s,list) or not 3<=len(s)<=10000 or not isinstance(rules,list) or not 1<=len(rules)<=32:
        raise InputError("performance requires 3–10000 samples and 1–32 rules")
    t=[]
    for sample in s:
        if not isinstance(sample,dict):raise InputError("performance sample must be an object")
        allow({"time","subjects","faces"},sample,"performance sample")
        at=numeric(sample.get("time"),"time",0,3600)
        if t and at-t[-1]<.001-1e-9:raise InputError("performance times must strictly increase by at least 1 ms")
        for k in ("subjects","faces"):
            if k in sample and (not isinstance(sample[k],dict) or len(sample[k])>128):raise InputError(f"{k} must be an object with at most 128 subjects")
        t.append(at)
    ids=set();out=[]
    for r in rules:
        if not isinstance(r,dict):raise InputError("each performance rule must be an object")
        k=_name(r.get("id"))
        if k in ids:raise InputError("performance rule IDs must be unique")
        ids.add(k)
        out.append(_run(r,np.array(t),s,scale))
    code=2 if any(r["status"]=="inconclusive" for r in out) else 1 if any(r["status"]=="fail" for r in out) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"findings":out}
