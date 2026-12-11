"""Compare a delivery against its synchronized master, using decoded luma."""
from __future__ import annotations

import math
from pathlib import Path
from itertools import zip_longest

import numpy as np
from PIL import Image

from .core import InputError, allow, numeric, probe, stream_frames, window

FIELDS={"min_ssim","min_psnr_db","min_detail_ratio","max_detail_ratio","max_temporal_residual","max_mae"}
METRICS={"min_ssim":"ssim","min_psnr_db":"psnr_db","min_detail_ratio":"detail_ratio",
         "max_detail_ratio":"detail_ratio","max_temporal_residual":"temporal_residual","max_mae":"mae"}


def validate_quality(cfg,meta):
    if not isinstance(cfg,dict) or type(cfg.get("version")) is not int or cfg["version"]!=1:
        raise InputError("quality contract needs version 1")
    allow({"version","sample_fps","analysis_width","max_duration_delta_s","regions"},cfg,"quality contract")
    hz=cfg.get("sample_fps",12);w=cfg.get("analysis_width",640)
    if type(hz) is not int or not 2<=hz<=60 or type(w) is not int or not 128<=w<=1440:
        raise InputError("quality requires sample_fps 2–60 and analysis_width 128–1440")
    tol=numeric(cfg.get("max_duration_delta_s",.05),"max_duration_delta_s",0,1)
    regions=cfg.get("regions")
    if not isinstance(regions,list) or not 1<=len(regions)<=12:raise InputError("quality needs 1–12 regions")
    out=[];names=set()
    for obj in regions:
        if not isinstance(obj,dict):raise InputError("quality region must be an object")
        allow({"id","region","start","end","max_bad_fraction"}|FIELDS,obj,"quality region")
        r=dict(obj);k=r.get("id")
        if not isinstance(k,str) or not k.strip() or len(k)>80 or k in names:raise InputError("quality region IDs must be unique, 1–80 chars")
        names.add(k)
        if not r.keys()&FIELDS:raise InputError(f"{k}: specify at least one quality limit")
        coords=r.get("region",[0.,0.,1.,1.])
        if not isinstance(coords,list) or len(coords)!=4:raise InputError("region must be [x,y,w,h]")
        x,y,a,b=[numeric(q,"quality region",0,1) for q in coords]
        if min(a,b)<.02 or x+a>1.000001 or y+b>1.000001:raise InputError("region must fit inside the canvas")
        r["region"]=[x,y,a,b]
        r["start"]=numeric(r.get("start",0),"start",0,600)
        r["end"]=numeric(r.get("end",meta.duration),"end",r["start"],600)
        if r["end"]-r["start"]<3/hz-1e-7:raise InputError("quality region needs at least three samples")
        r["max_bad_fraction"]=numeric(r.get("max_bad_fraction",0),"max_bad_fraction",0,.99)
        for f in r.keys()&FIELDS:
            hi=100 if f=="min_psnr_db" else 8 if f.endswith("detail_ratio") else 1
            r[f]=numeric(r[f],f,0,hi)
        if r.get("min_detail_ratio",0)>r.get("max_detail_ratio",8):raise InputError("detail range is inverted")
        out.append(r)
    return hz,w,tol,out


def _ssim(a,b):
    # Non-overlapping 8x8 local blocks, not the Gaussian-weighted reference SSIM implementation.
    def tiles(x):
        h,w=x.shape
        return x[:h//8*8,:w//8*8].reshape(h//8,8,w//8,8).transpose(0,2,1,3).reshape(-1,64)
    aa,bb=tiles(a),tiles(b)
    am,bm=aa.mean(axis=1),bb.mean(axis=1)
    da,db=aa-am[:,None],bb-bm[:,None]
    p=(2*am*bm+.0001)*(2*np.mean(da*db,axis=1)+.0009)
    q=(am*am+bm*bm+.0001)*(np.mean(da*da,axis=1)+np.mean(db*db,axis=1)+.0009)
    return float(np.mean(p/q))


def _detail(a):
    return float((np.abs(np.diff(a,axis=0)).mean()+np.abs(np.diff(a,axis=1)).mean())*.5)


def _metrics(a,b,prev):
    d=b-a; mse=float(np.mean(d*d)); d0=_detail(a)
    return {"ssim":_ssim(a,b),"psnr_db":min(100.,-10*math.log10(max(mse,1e-10))),
            "detail_ratio":_detail(b)/d0 if d0>=.001 else None,"mae":float(np.abs(d).mean()),
            "temporal_residual":float(np.abs(d-prev).mean()) if prev is not None else None},d


def _proof(a,b,out,name):
    x=(a*255).astype("uint8");y=(b*255).astype("uint8")
    d=np.abs(b-a);r=np.uint8(np.clip(d*1400,0,255))
    heat=np.stack((r,np.uint8(r*.3),np.uint8(r*.1)),axis=-1)
    sheet=Image.new("RGB",(x.shape[1]*3,x.shape[0]))
    for j,pixels in enumerate((x,y,heat)):
        sheet.paste(Image.fromarray(pixels).convert("RGB"),(j*x.shape[1],0))
    if sheet.width>1600:sheet.thumbnail((1600,1200))
    sheet.save(out/name,optimize=True)
    return name


def _group(samples,hz):
    spans=[]
    for j in samples:
        if not spans or j>spans[-1][1]+1:spans.append([j,j])
        else:spans[-1][1]=j
    return [{"start":round(a/hz,6),"end":round((b+1)/hz,6)} for a,b in spans[:128]]


def compare_quality(master:Path,candidate:Path,cfg,out:Path):
    a=probe(master);b=probe(candidate)
    if a.timing!="video" or b.timing!="video":raise InputError("quality comparison currently requires two video files")
    hz,w,tol,regions=validate_quality(cfg,a)
    out.mkdir(parents=True,exist_ok=False)
    if a.width*b.height!=b.width*a.height or abs(a.duration-b.duration)>tol+1e-7:
        return _result([{"rule":"aligned-media","status":"inconclusive","message":"Canvas aspect or duration differs. Use exports of the identical cut, geometry and timing."}])
    height=round(a.height/a.width*w)
    if not 64<=height<=2560:raise InputError("quality analysis height must be 64–2560")
    end=max(r["end"] for r in regions)
    if end>min(a.duration,b.duration)+1/hz:raise InputError("quality window extends past the paired media")
    if w*height*end*hz>800_000_000:raise InputError("quality exceeds pixel budget; use shorter windows or lower sample rate")
    states=[]
    for r in regions:
        x,y,xx,yy=window(r["region"],w,height)
        if min(xx-x,yy-y)<16:raise InputError("quality region needs at least 16×16 pixels")
        states.append({"r":r,"box":(x,y,xx,yy),"metric":{},"bad":[],"samples":0,"prev":None,"prev_i":None,"worst":None})
    with_frames=0
    for i,(aa,bb) in enumerate(zip_longest(stream_frames(master,w,height,hz,end),stream_frames(candidate,w,height,hz,end))):
        if aa is None or bb is None:
            return _result([{"rule":"aligned-media","status":"inconclusive","message":"The streams did not yield equal presentation samples."}])
        with_frames+=1
        for s in states:
            r=s["r"]
            if not r["start"]<=i/hz<r["end"]:continue
            x,y,xx,yy=s["box"]; t_a=aa[y:yy,x:xx].astype(np.float32)/255.; t_b=bb[y:yy,x:xx].astype(np.float32)/255.
            measurements,delta=_metrics(t_a,t_b,s["prev"] if s["prev_i"]==i-1 else None)
            s["prev"]=delta;s["prev_i"]=i;s["samples"]+=1
            for k,n in measurements.items():
                if n is not None:s["metric"].setdefault(k,[]).append(n)
            failed=False
            for k in r.keys()&FIELDS:
                n=measurements[METRICS[k]]
                if n is not None and ((k.startswith("min_") and n<r[k]) or (k.startswith("max_") and n>r[k])):
                    failed=True
            if failed:s["bad"].append(i)
            score=measurements["mae"]+2*(measurements["temporal_residual"] or 0) if failed else -1.
            if score>=0 and (s["worst"] is None or score>s["worst"][0]):s["worst"]=(score,t_a,t_b,i)
    findings=[]
    for n,s in enumerate(states,1):
        r=s["r"];m=s["metric"]; count=s["samples"];region=r["region"]
        if count<3 or any(len(m.get(METRICS[k],[]))<max(1,count-1) for k in r.keys()&FIELDS):
            findings.append({"rule":r["id"],"status":"inconclusive","message":"Missing sample coverage or no measurable reference texture.","region":region})
            continue
        ratio=len(s["bad"])/count
        fail=ratio>r["max_bad_fraction"]+1e-8
        summary={k:{p:round(float(np.percentile(vals,percent)),6) for p,percent in (("p05",5),("p50",50),("p95",95))} for k,vals in m.items()}
        worst=s["worst"];evidence=[_proof(worst[1],worst[2],out,f"quality-{n:02}.png")] if worst is not None else []
        findings.append({"rule":r["id"],"status":"fail" if fail else "pass","message":f"{len(s['bad'])}/{count} sampled frames exceeded a limit.",
                         "region":region,"bad_fraction":round(ratio,6),"sample_count":count,"metrics":summary,
                         "intervals":_group(s["bad"],hz),"evidence":evidence,"evidence_time_s": round(worst[3]/hz,6) if worst else None})
    return _result(findings,{"sample_fps":hz,"analysis_width":w,"analysis_height":height,"paired_frames":with_frames,
                             "metrics":"decoded luma, 8x8 block SSIM, gradient ratio, temporal residual"})


def _result(findings,metrics=None):
    code=2 if any(f["status"]=="inconclusive" for f in findings) else 1 if any(f["status"]=="fail" for f in findings) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"findings":findings,"measurement":metrics or {}}
