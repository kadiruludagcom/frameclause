"""Local audio analysis on decoded PCM: peak/RMS, silence and sustained near-full-scale bursts."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import numpy as np

from .core import AUDIO_DEMUXERS, InputError, allow, numeric, probe, tool

RATE = 48000
HOP = 960
MAX_SECONDS = 600


def validate_sound(raw):
    if not isinstance(raw, dict) or not raw: raise InputError("audio contract must be a nonempty object")
    allow({"required","stream","start","end","max_peak_dbfs","min_rms_dbfs","silence",
           "near_clip"},raw,"audio contract")
    c=dict(raw)
    c.setdefault("required",True)
    c.setdefault("stream",0)
    c.setdefault("start",0.)
    if type(c["required"]) is not bool or type(c["stream"]) is not int or not 0<=c["stream"]<=15:
        raise InputError("audio required must be boolean, stream must be 0–15")
    c["start"]=numeric(c["start"],"audio.start",0,86400)
    if "end" in c:
        c["end"]=numeric(c["end"],"audio.end",.02,86400)
        if c["end"]<=c["start"]:raise InputError("audio.end must follow audio.start")
    for k in ("max_peak_dbfs","min_rms_dbfs"):
        if k in c:c[k]=numeric(c[k],k,-120,0)
    for k,keys,defaults in [
        ("silence",{"threshold_dbfs","min_duration_s"},{"threshold_dbfs":-55.,"min_duration_s":.4}),
        ("near_clip",{"threshold_dbfs","min_samples"},{"threshold_dbfs":-.15,"min_samples":3})
    ]:
        if k not in c:continue
        spec=c[k]
        if not isinstance(spec,dict):raise InputError(f"{k} must be an object")
        allow(keys,spec,k)
        spec={**defaults,**spec}
        spec["threshold_dbfs"]=numeric(spec["threshold_dbfs"],f"{k}.threshold_dbfs",-120,0)
        if k=="silence":spec["min_duration_s"]=numeric(spec["min_duration_s"],"silence.min_duration_s",.02,120)
        elif type(spec["min_samples"]) is not int or not 2<=spec["min_samples"]<=RATE:
            raise InputError("near_clip.min_samples must be an integer from 2 to 48000")
        c[k]=spec
    return c


def db(v):
    return round(20*math.log10(max(float(v),1e-6)),5)


def _channels(media,idx):
    try:
        r=subprocess.run([tool("ffprobe"),"-v","error","-protocol_whitelist","file","-format_whitelist",AUDIO_DEMUXERS,"-select_streams",f"a:{idx}",
                          "-show_entries","stream=channels","-of","csv=p=0",str(media.resolve())],
                         capture_output=True,check=True,timeout=20,text=True)
        n=int(r.stdout.strip()) if r.stdout.strip() else 0
    except (ValueError,subprocess.SubprocessError,OSError) as e:
        raise InputError("could not inspect the audio stream") from e
    if n>8 or n<0:raise InputError("audio analysis supports at most 8 channels")
    return n


def _blocks(media,idx,start,duration,n):
    args=[tool("ffmpeg"),"-v","error","-nostdin","-xerror","-protocol_whitelist","file","-format_whitelist",AUDIO_DEMUXERS,"-ss",f"{start:.6f}",
          "-i",str(media.resolve()),"-map",f"0:a:{idx}","-t",f"{duration:.6f}","-vn","-sn","-dn",
          "-ar",str(RATE),"-ac",str(n),"-c:a","pcm_f32le","-f","f32le","-"]
    import tempfile
    with tempfile.TemporaryFile() as err:
        with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=err) as proc:
            try:
                while raw:=proc.stdout.read(HOP*n*4):
                    if len(raw)%(n*4):raise InputError("audio decoder wrote a partial PCM sample")
                    values=np.frombuffer(raw,dtype="<f4").reshape(-1,n)
                    if not np.isfinite(values).all():raise InputError("non-finite PCM data")
                    yield values
                if proc.wait(timeout=15):raise InputError("audio decoder failed")
            finally:
                if proc.poll() is None:proc.kill()


def _length(media:Path):
    if media.suffix.lower() in {".wav",".flac",".mp3",".m4a",".aac",".ogg",".opus",".aiff",".aif"}:
        if not media.is_file():raise InputError("not a local audio file")
        try:
            r=subprocess.run([tool("ffprobe"),"-v","error","-protocol_whitelist","file","-format_whitelist",AUDIO_DEMUXERS,"-show_entries",
                              "format=duration","-of","json",str(media.resolve())],capture_output=True,check=True,timeout=20)
            length=float(json.loads(r.stdout)["format"]["duration"])
            if not math.isfinite(length) or length<=0:raise ValueError("bad duration")
            return length,True
        except (ValueError,KeyError,subprocess.SubprocessError,OSError) as exc:
            raise InputError("could not inspect audio duration") from exc
    meta=probe(media)
    return meta.duration,meta.audio


def evaluate_sound(media:Path, contract:dict, *, max_media_duration=None):
    c=validate_sound(contract);length,has_audio=_length(media)
    if max_media_duration is not None and length>max_media_duration:
        raise InputError(f"project/bridge media may not exceed {max_media_duration} seconds")
    start=c["start"];end=c.get("end",length)
    if start>=end or end>length+.05:raise InputError("audio range is outside the media")
    if end-start>MAX_SECONDS:raise InputError("audio analysis is limited to 10 minutes per check")
    n=_channels(media,c["stream"]) if has_audio else 0
    def finding(rule,status,message,intervals=None,value=None):
        return {"rule":rule,"kind":"audio","status":status,"severity":{"pass":None,"fail":"error","inconclusive":"warning"}[status],
                "message":message,"intervals":intervals or [],"value":value}
    if not n:
        if c["required"]:return _report([finding("stream","fail","Selected audio stream is missing.")],c,{})
        if set(c)&{"silence","near_clip","max_peak_dbfs","min_rms_dbfs"}:
            return _report([finding("stream","inconclusive","Optional stream is absent; requested measurements could not run.")],c,{})
        return _report([finding("stream","pass","No audio stream required.")],c,{})
    total=peak=0.; samples=0
    silent_at=None; silent=[]; n_silent=0
    clip=[]; n_clip=0; max_run=0
    starts=[None]*n
    silence=c.get("silence"); clipping=c.get("near_clip")
    def register(target,a,b,extra=None):
        if len(target)<100:target.append({"start":round(a,6),"end":round(b,6),**(extra or {})})
    for data in _blocks(media,c["stream"],start,end-start,n):
        before=samples; samples+=len(data)
        power=np.square(data,dtype=np.float64)
        total+=float(power.sum());peak=max(peak,float(np.abs(data).max()))
        t=start+before/RATE
        if silence:
            # A region is silent only when every channel is below the configured RMS level.
            quiet=db(np.sqrt(power.mean(axis=0)).max())<silence["threshold_dbfs"]
            if quiet and silent_at is None:silent_at=t
            if not quiet and silent_at is not None:
                if t-silent_at>=silence["min_duration_s"]-1e-8:
                    n_silent+=1;register(silent,silent_at,t)
                silent_at=None
        if clipping:
            threshold=10**(clipping["threshold_dbfs"]/20)
            for ch in range(n):
                high=np.abs(data[:,ch])>=threshold
                changes=np.flatnonzero(high[1:]!=high[:-1])+1
                begins=np.r_[0,changes];ends=np.r_[changes,len(high)]
                for j,k in zip(begins,ends):
                    if high[j]:
                        if starts[ch] is None:starts[ch]=before+int(j)
                        if k==len(high):continue
                        close=before+int(k)
                    elif starts[ch] is not None:close=before+int(j)
                    else:continue
                    count=close-starts[ch];max_run=max(max_run,count)
                    if count>=clipping["min_samples"]:
                        n_clip+=1;register(clip,start+starts[ch]/RATE,start+close/RATE,{"channel":ch+1,"samples":count})
                    starts[ch]=None
    if not samples:return _report([finding("stream","inconclusive","Audio stream produced no PCM samples.")],c,{})
    stop=start+samples/RATE
    if silent_at is not None and stop-silent_at>=silence["min_duration_s"]-1e-8:
        n_silent+=1;register(silent,silent_at,stop)
    if clipping:
        for ch,a in enumerate(starts):
            if a is None:continue
            count=samples-a;max_run=max(max_run,count)
            if count>=clipping["min_samples"]:
                n_clip+=1;register(clip,start+a/RATE,stop,{"channel":ch+1,"samples":count})
    end_delta=max(0.,end-stop)
    peak_db=db(peak);rms_db=db(math.sqrt(total/(samples*n)))
    rows=[finding("stream","pass","Selected audio stream decoded.")]
    if end_delta>.06:
        rows.append(finding("coverage","inconclusive","Audio ended before the requested analysis window.",[{"start":round(stop,6),"end":round(end,6)}]))
    for k,val,limit_rel in (("max_peak_dbfs",peak_db,lambda a,b:a<=b),("min_rms_dbfs",rms_db,lambda a,b:a>=b)):
        if k in c:
            ok=limit_rel(val,c[k]);rows.append(finding(k,"pass" if ok else "fail",f"Measured {val:.2f} dBFS; limit {c[k]} dBFS.",value=val))
    if silence:rows.append(finding("silence","fail" if n_silent else "pass",f"{n_silent} long silent interval(s).",silent,n_silent))
    if clipping: rows.append(finding("near_clip","fail" if n_clip else "pass",f"{n_clip} sustained near-full-scale burst(s).",clip,n_clip))
    return _report(rows,c,{"channels":n,"analysis_rate":RATE,"sample_peak_dbfs":peak_db,"rms_dbfs":rms_db,
                           "decoded_seconds":round(samples/RATE,6),"max_consecutive_near_full_scale_samples":max_run})


def _report(rows,c,metrics):
    code=2 if any(r["status"]=="inconclusive" for r in rows) else 1 if any(r["status"]=="fail" for r in rows) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"findings":rows,"contract":c,"metrics":metrics}
