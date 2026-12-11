"""Renderer-neutral world checks using explicitly named, observed signals."""
from __future__ import annotations
from copy import deepcopy
import math
import re

from .core import InputError
from .motion_repair import number

NAME=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
KINDS={"range","step","distance","route","signal","stays-attached","cycles"}


def name(s):
    if not isinstance(s,str) or not NAME.fullmatch(s):
        raise InputError("Expected a short signal or rule name.")
    return s


def xyz(v):
    if not isinstance(v,list) or len(v)!=3:
        raise InputError("Position must be an XYZ array.")
    return [number(x,-1e5,1e5) for x in v]


def nearest(p, path):
    best=None
    for a,b in zip(path,path[1:]):
        vec=[s-r for r,s in zip(a,b)]
        norm=sum(x*x for x in vec)
        if norm<=1e-12:
            raise InputError("A route cannot contain repeated consecutive points.")
        u=max(0.,min(1.,sum((s-r)*v for r,s,v in zip(a,p,vec))/norm))
        q=[r+u*v for r,v in zip(a,vec)]
        d=math.dist(p,q)
        if best is None or d<best[0]:
            best=(d,q)
    return best


def world_check(doc, *, repair=False):
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc["version"]!=1:
        raise InputError("Expected world trace version 1.")
    frames=doc.get("samples")
    rules=doc.get("rules")
    if not isinstance(frames,list) or not 2<=len(frames)<=1200 or not isinstance(rules,list) or not 1<=len(rules)<=96:
        raise InputError("Supply 2–1200 samples and 1–96 world rules.")
    fixed=deepcopy(doc)
    frames=fixed["samples"]
    times=[]
    for f in frames:
        if not isinstance(f,dict) or not isinstance(f.get("channels"),dict) or len(f["channels"])>128:
            raise InputError("Each sample needs an object with up to 128 channels.")
        t=number(f.get("time"),0,600)
        if times and t<=times[-1]:
            raise InputError("World sample times must increase.")
        times.append(t)
    seen=set()
    # Only one auto-fix can own a particular channel, avoiding conflicting edits.
    owners=set()
    for r in rules:
        if not isinstance(r,dict):
            raise InputError("World rule must be an object.")
        k=r.get("type"); i=name(r.get("id")); ch=name(r.get("channel"))
        if not isinstance(k,str) or k not in KINDS or i in seen:
            raise InputError("Unknown world rule type or duplicate rule ID.")
        seen.add(i)
        if "repair_max" in r:
            if k not in {"range","route"} or ch in owners:
                raise InputError("Only one bounded range/route repair can own a channel.")
            number(r["repair_max"],0,20)
            owners.add(ch)

    def evaluate(r, editing=False):
        k=r["type"]; ch=r["channel"]; vals=[]; prev=None
        if k in {"distance","stays-attached","signal"}:
            other=name(r.get("other"))
        if k in {"range","distance"}:
            lo=number(r.get("min"),-1e5,1e5);hi=number(r.get("max"),lo,1e5)
        if k=="route":
            raw=r.get("points")
            if not isinstance(raw,list) or not 2<=len(raw)<=128:
                raise InputError("Route requires 2–128 control points.")
            path=[xyz(p) for p in raw]
            nearest(path[0],path)
        if k in {"step","route","stays-attached"}:
            eps=number(r.get("max_error"),.000001,1e5)
        if k=="stays-attached":
            offset=xyz(r.get("offset",[0,0,0]))
        if k=="signal":
            # Gate events such as a vehicle entering on red.
            trigger=r.get("when",True); allowed=r.get("allowed")
            if type(trigger) not in {str,bool} or not isinstance(allowed,list) or not 1<=len(allowed)<=16 or any(type(v) not in {str,bool} for v in allowed):
                raise InputError("Signal requires a trigger and allowed state list.")
        if k=="cycles":
            low=number(r.get("low"),-1e5,1e5); high=number(r.get("high"),low,1e5)
            count=r.get("min_count")
            if low==high or type(count) is not int or not 1<=count<=120:
                raise InputError("Cycle requires distinct low/high thresholds and positive count.")
        misses=0; edits=0; count_found=0; phase=0
        start=number(r.get("start",times[0]),0,600); end=number(r.get("end",times[-1]),0,600)
        if end<start:
            raise InputError("World rule window is reversed.")
        for t,frame in zip(times,frames):
            if not start<=t<=end:
                continue
            d=frame["channels"]
            if ch not in d or (k in {"distance","stays-attached","signal"} and other not in d):
                misses+=1; prev=None; phase=0
                continue
            v=d[ch]; checked=None; candidate=None
            if k=="range":
                v=number(v,-1e5,1e5); candidate=max(lo,min(hi,v)); checked=abs(v-candidate)
            elif k=="route":
                checked0,candidate=nearest(xyz(v),path); checked=max(0,checked0-eps)
                if checked and editing and checked0<=r.get("repair_max",-1):
                    d[ch]=candidate;edits+=1
                candidate=None
            elif k=="distance":
                dist=math.dist(xyz(v),xyz(d[other])); checked=max(0,lo-dist,dist-hi)
            elif k=="stays-attached":
                target=[a+b for a,b in zip(xyz(d[other]),offset)]
                checked=max(0,math.dist(xyz(v),target)-eps)
            elif k=="step":
                v=xyz(v) if isinstance(v,list) else number(v,-1e5,1e5)
                if prev is not None:
                    if type(v) is not type(prev):
                        raise InputError("Step signal cannot mix positions and scalars.")
                    checked=max(0,(math.dist(v,prev) if isinstance(v,list) else abs(v-prev))-eps)
                prev=v
            elif k=="signal":
                state=d[other]
                if type(v) not in {str,bool} or type(state) not in {str,bool}:
                    raise InputError("Signal states must be strings or booleans.")
                if v==trigger:
                    checked=int(state not in allowed)
            else:
                v=number(v,-1e5,1e5)
                if v<=low:
                    count_found+=int(phase==2)
                    phase=1
                elif v>=high and phase==1:
                    phase=2
            if checked is not None:
                vals.append((t,checked))
                if candidate is not None and editing and 0<checked<=r.get("repair_max",-1):
                    d[ch]=candidate;edits+=1
        if k=="cycles" and not misses and sum(start<=t<=end for t in times)>=3:
            vals=[(times[-1],max(0,count-count_found))]
        bad=[(t,e) for t,e in vals if e>1e-8]
        worst=max(bad,key=lambda item:item[1]) if bad else None
        status="fail" if bad else "inconclusive" if misses or not vals else "pass"
        return dict(rule=r["id"],kind=k,status=status,checked_samples=len(vals),missing_samples=misses,
                    worst_time_s=worst[0] if worst else None,max_error=worst[1] if worst else 0,
                    cycles=count_found if k=="cycles" else None),edits

    before=[evaluate(r)[0] for r in rules]
    applied=[]
    if repair:
        for r in rules:
            if "repair_max" in r:
                _,n=evaluate(r,editing=True)
                if n:
                    applied.append({"rule":r["id"],"channel":r["channel"],"changed_samples":n})
    after=[evaluate(r)[0] for r in rules]
    regressions=[a["rule"] for b,a in zip(before,after) if b["status"]=="pass" and a["status"]!="pass"]
    if regressions:
        fixed=deepcopy(doc)
    code=2 if regressions or any(x["status"]=="inconclusive" for x in after) else int(any(x["status"]=="fail" for x in after))
    return fixed,dict(schema=1,decision=("pass","fail","needs_review")[code],exit_code=code,before=before,
                      findings=after,applied=applied if not regressions else [],rejected_regressions=regressions,
                      coverage="Renderer telemetry at supplied samples; no pixel semantics, between-sample proofs or automatic asset generation.")
