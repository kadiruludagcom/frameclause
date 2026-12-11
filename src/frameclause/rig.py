"""Deterministic opt-in world-space checks on renderer-exported motion telemetry."""
from __future__ import annotations
import json, math
from pathlib import Path
import numpy as np
from .core import InputError, allow, numeric

TYPES={"foot_slide","floor_penetration","bone_length","ballistic","joint_angle","joint_jump","capsule_overlap"}

def _name(v,label):
    if not isinstance(v,str) or not v.strip() or len(v)>80:
        raise InputError(f"{label} requires a joint or rule name (1–80 characters)")
    return v

def _window(rule,t):
    lo=numeric(rule.get("start",float(t[0])),"start",0,3600)
    hi=numeric(rule.get("end",float(t[-1])),"end",0,3600)
    if hi<=lo: raise InputError("rule end must follow start")
    return (t>=lo-1e-7)&(t<=hi+1e-7),lo,hi

def read_rig(path:Path):
    try:
        if path.stat().st_size>16*1024**2: raise InputError("rig telemetry exceeds 16 MiB")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,ValueError) as exc: raise InputError(f"cannot read rig telemetry: {exc}") from exc

def rig_check(doc):
    if not isinstance(doc,dict) or type(doc.get("version")) is not int or doc["version"]!=1:
        raise InputError("rig telemetry must contain version: 1")
    allow({"version","units","up_axis","samples","rules"},doc,"rig")
    up=doc.get("up_axis")
    if doc.get("units")!="m" or up not in ("y","z"):
        raise InputError("rig telemetry requires units 'm' and up_axis 'y' or 'z'")
    axis=1 if up=="y" else 2
    samples=doc.get("samples")
    rules=doc.get("rules")
    if not isinstance(samples,list) or not 2<=len(samples)<=10000:
        raise InputError("rig must contain 2–10,000 timed samples")
    if not isinstance(rules,list) or not 1<=len(rules)<=32:
        raise InputError("rig must contain 1–32 rules")
    last=-1.; times=[]; rows=[]
    for entry in samples:
        if not isinstance(entry,dict):raise InputError("sample must be an object")
        allow({"time","joints"},entry,"sample")
        at=numeric(entry.get("time"),"sample time",0,3600)
        if at-last<.001-1e-8:raise InputError("sample times must increase by at least 1 ms")
        joints=entry.get("joints")
        if not isinstance(joints,dict) or not 1<=len(joints)<=128:raise InputError("sample needs 1–128 joints")
        for key,xyz in joints.items():
            _name(key,"joint")
            if not isinstance(xyz,list) or len(xyz)!=3:raise InputError(f"{key}: coordinate must be [x,y,z]")
            for x in xyz:numeric(x,key,-100000,100000)
        last=at;times.append(at);rows.append(joints)
    t=np.array(times); findings=[];ids=set()
    for rule in rules:
        if not isinstance(rule,dict):raise InputError("rig rule must be an object")
        k=rule.get("type")
        rid=_name(rule.get("id"),"rule id")
        if rid in ids:raise InputError(f"{rid}: duplicate rule")
        ids.add(rid)
        if not isinstance(k,str) or k not in TYPES:raise InputError(f"{rid}: invalid rig rule type")
        keys={"foot_slide":{"max_drift_m","max_speed_mps"},"floor_penetration":{"floor_m","max_depth_m"},
              "bone_length":{"other_joint","rest_m","max_deviation_ratio"},
              "ballistic":{"gravity_mps2","max_vertical_error_m","max_horizontal_error_m"},
              "joint_angle":{"parent_joint","child_joint","min_deg","max_deg"},
              "joint_jump":{"max_step_m","max_speed_mps"},
              "capsule_overlap":{"tip_joint","other_joint","other_tip_joint","radius_m","other_radius_m","max_overlap_m"}}[k]
        allow({"id","type","joint","start","end","max_gap_s"}|keys,rule,rid)
        if k in {"foot_slide","ballistic"} and not {"start","end"}<=rule.keys():
            raise InputError(f"{rid}: explicitly declare the contact or free-flight interval")
        joint=_name(rule.get("joint"),rid)
        other=_name(rule.get("other_joint"),rid) if k=="bone_length" else None
        parent=_name(rule.get("parent_joint"),rid) if k=="joint_angle" else None
        child=_name(rule.get("child_joint"),rid) if k=="joint_angle" else None
        capsule=tuple(_name(rule.get(key),rid) for key in ("tip_joint","other_joint","other_tip_joint")) if k=="capsule_overlap" else ()
        if capsule and len(set((joint,*capsule)))!=4:
            raise InputError("capsule overlap requires four distinct named joints")
        required={v for v in (joint,other,parent,child,*capsule) if v is not None}
        if k=="joint_angle" and len(required)!=3:raise InputError("joint angle needs three distinct joints")
        if k=="bone_length" and other==joint:raise InputError("bone length needs two distinct joints")
        mask,lo,hi=_window(rule,t)
        seq=[rows[i] for i in np.flatnonzero(mask)]
        selected=t[mask]
        gap=numeric(rule.get("max_gap_s",.125),"max_gap_s",.001,5)
        rec={"rule":rid,"kind":k,"joint":joint,"window_start":lo,"window_end":hi}
        if (len(selected)<(5 if k=="ballistic" else 2) or (len(selected) and
            max(selected[0]-lo,hi-selected[-1],float(np.diff(selected).max(initial=0)))>gap+1e-8)
            or any(not required <= row.keys() for row in seq)):
            findings.append({**rec,"status":"inconclusive","severity":"warning","message":"Incomplete joint samples or undersampled interval."})
            continue
        a=np.array([row[joint] for row in seq]); horiz=np.delete(a,axis,axis=1)
        secs=selected-selected[0]
        point_times=selected
        if k=="foot_slide":
            drift=np.linalg.norm(horiz-horiz[0],axis=1)
            speed=np.r_[0.,np.linalg.norm(np.diff(horiz,axis=0),axis=1)/np.diff(selected)]
            metrics=[("drift_m",drift,numeric(rule.get("max_drift_m",.03),"max_drift_m",.0001,100)),
                     ("speed_mps",speed,numeric(rule.get("max_speed_mps",.6),"max_speed_mps",.001,100))]
        elif k=="floor_penetration":
            depth=np.maximum(0,numeric(rule.get("floor_m",0),"floor_m",-100000,100000)-a[:,axis])
            metrics=[("depth_m",depth,numeric(rule.get("max_depth_m",.015),"max_depth_m",0,100))]
        elif k=="bone_length":
            b=np.array([row[other] for row in seq])
            rest=numeric(rule.get("rest_m"),"rest_m",.0001,1000)
            metrics=[("deviation_ratio",abs(np.linalg.norm(a-b,axis=1)-rest)/rest,
                      numeric(rule.get("max_deviation_ratio",.08),"max_deviation_ratio",0,2))]
        elif k=="capsule_overlap":
            tip,on,off=[np.asarray([row[n] for row in seq]) for n in capsule]
            radii=numeric(rule.get("radius_m"),"radius_m",.0001,100)+numeric(rule.get("other_radius_m"),"other_radius_m",.0001,100)
            distance=np.array([_segment_distance(p,q,u,v) for p,q,u,v in zip(a,tip,on,off)])
            metrics=[("overlap_m",np.maximum(0,radii-distance),numeric(rule.get("max_overlap_m",.01),"max_overlap_m",0,100))]
        elif k=="joint_jump":
            step=np.r_[0.,np.linalg.norm(np.diff(a,axis=0),axis=1)]
            speed=np.r_[0.,step[1:]/np.diff(selected)]
            metrics=[("step_m",step,numeric(rule.get("max_step_m",.25),"max_step_m",.0001,1000)),
                     ("speed_mps",speed,numeric(rule.get("max_speed_mps",6.),"max_speed_mps",.001,10000))]
        elif k=="joint_angle":
            low=numeric(rule.get("min_deg",0),"min_deg",0,180)
            high=numeric(rule.get("max_deg",180),"max_deg",0,180)
            if high<low: raise InputError("max_deg must not be below min_deg")
            u=np.array([row[parent] for row in seq])-a
            v=np.array([row[child] for row in seq])-a
            norms=np.linalg.norm(u,axis=1)*np.linalg.norm(v,axis=1)
            if min(norms)<1e-10:
                findings.append({**rec,"status":"inconclusive","severity":"warning","message":"Joint angle undefined: coinciding joint positions."})
                continue
            angle=np.degrees(np.arccos(np.clip(np.sum(u*v,axis=1)/norms,-1.,1.)))
            rec["observed_degrees"]={"min":round(float(angle.min()),4),"max":round(float(angle.max()),4)}
            metrics=[("below_min_deg",np.maximum(0,low-angle),0.),("above_max_deg",np.maximum(0,angle-high),0.)]
        else:
            g=numeric(rule.get("gravity_mps2",9.81),"gravity_mps2",.001,100)
            # Fit unknown release velocity and position with gravity fixed by the contract.
            design=np.column_stack((secs,np.ones_like(secs)))
            vert=a[:,axis]+.5*g*secs**2
            err=abs(vert-design@np.linalg.lstsq(design,vert,rcond=None)[0])
            lateral=np.linalg.norm(horiz-design@np.linalg.lstsq(design,horiz,rcond=None)[0],axis=1)
            metrics=[("vertical_error_m",err,numeric(rule.get("max_vertical_error_m",.05),"max_vertical_error_m",0,100)),
                     ("horizontal_error_m",lateral,numeric(rule.get("max_horizontal_error_m",.05),"max_horizontal_error_m",0,100))]
        failed=np.logical_or.reduce([values>limit+1e-9 for _,values,limit in metrics])
        summary={name:{"max":round(float(values.max()),6),"limit":limit} for name,values,limit in metrics}
        groups=np.split(np.flatnonzero(failed),np.flatnonzero(np.diff(np.flatnonzero(failed))>1)+1) if failed.any() else []
        interval=[{"start":round(float(point_times[ix[0]]),6),"end":round(float(point_times[ix[-1]]),6)} for ix in groups[:128]]
        findings.append({**rec,"status":"fail" if groups else "pass","severity":"error" if groups else None,
                         "metrics":summary,"intervals":interval,"interval_count":len(groups)})
    code=2 if any(f["status"]=="inconclusive" for f in findings) else 1 if any(f["status"]=="fail" for f in findings) else 0
    return {"schema":1,"exit_code":code,"decision":("pass","fail","needs_review")[code],"findings":findings}

def _segment_distance(a,b,c,d):
    """Closest points of finite segments; include all edges and possible interior minimum."""
    def point(x,p,q):
        v=q-p;n=float(v@v)
        return float(np.linalg.norm(x-p)) if n<1e-18 else float(np.linalg.norm(x-p-np.clip((x-p)@v/n,0,1)*v))
    edge=min(point(a,c,d),point(b,c,d),point(c,a,b),point(d,a,b))
    u,v,w=b-a,d-c,a-c
    aa,bb,cc,dd,ee=float(u@u),float(u@v),float(v@v),float(u@w),float(v@w)
    determinant=aa*cc-bb*bb
    if determinant<=max(1e-24,aa*cc*1e-12):return edge
    t=(bb*ee-cc*dd)/determinant; k=(aa*ee-bb*dd)/determinant
    return min(edge,float(np.linalg.norm(w+t*u-k*v))) if 0<=t<=1 and 0<=k<=1 else edge
