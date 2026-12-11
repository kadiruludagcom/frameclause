"""Evidence-bound acceptance criteria for a creative prompt."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path, PureWindowsPath

from .agent import file_hash
from .core import InputError, allow, numeric, probe

SOURCES = {"reviewer","renderer","ocr","agent"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
METRICS = {"width","height","fps","duration","audio"}
TYPES = {"media","fact","absence","order","continuity","text_quality","review"}


def load(path,limit=2_097_152):
    try:
        if path.stat().st_size>limit:raise InputError("brief input exceeds its file limit")
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError,UnicodeError,ValueError) as e:raise InputError(f"cannot read brief input: {e}") from e


def _object(x,name):
    if not isinstance(x,dict):raise InputError(f"{name} must be an object")
    return x


def _named(value):
    if not isinstance(value,str) or not ID.fullmatch(value):raise InputError("ID/fact must use 1–64 ASCII letters, digits, periods, underscores or hyphens")
    return value


def _scalar(v):
    if type(v) not in (bool,int,float,str):raise InputError("fact values must be boolean, number or short text")
    if type(v) in (int,float):numeric(v,"fact value",-1e9,1e9)
    if isinstance(v,str) and (not v.strip() or len(v)>512):raise InputError("text fact value must contain 1–512 characters")
    return v


def _same(a,b):
    return (type(a) is type(b) or type(a) in (int,float) and type(b) in (int,float)) and a==b


def _tokens(s):
    return " ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFKC",s).casefold(),re.UNICODE))


def prompt_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _path(root,ref):
    if not isinstance(ref,str) or not ref or len(ref)>512 or "\\" in ref or PureWindowsPath(ref).drive or Path(ref).is_absolute() or ".." in Path(ref).parts:
        raise InputError("evidence path must be workspace-relative and cannot traverse")
    try:
        p=(root/ref).resolve(strict=True);p.relative_to(root)
    except (ValueError,OSError,RuntimeError):raise InputError("evidence missing or outside workspace") from None
    if p.suffix.lower() not in {".png",".jpg",".jpeg",".webp",".json",".txt"} or not p.is_file() or p.stat().st_size>4_194_304:
        raise InputError("evidence must be a local image/text/JSON file up to 4 MiB")
    return p


def _valid_id(item,seen):
    id=_named(item.get("id"))
    if id in seen:raise InputError(f"duplicate ID: {id}")
    seen.add(id);return id


def check_brief(media:Path, brief, trace:dict|None=None, root:Path|None=None, *, max_duration=1800):
    root=(root or media.parent).resolve()
    brief=_object(brief,"brief")
    allow({"version","title","prompt","rules"},brief,"brief")
    prompt=brief.get("prompt")
    if type(brief.get("version")) is not int or brief["version"]!=1 or not isinstance(prompt,str) or not prompt.strip() or len(prompt)>12000:
        raise InputError("brief requires version 1 and a 1–12000 character prompt")
    if "title" in brief and (not isinstance(brief["title"],str) or len(brief["title"])>128):
        raise InputError("invalid brief title")
    rules=brief.get("rules")
    if not isinstance(rules,list) or not 1<=len(rules)<=64:raise InputError("brief needs 1–64 rules")
    meta=probe(media)
    if meta.duration>max_duration:raise InputError("media exceeds brief-check duration limit")
    if not media.is_file() or media.stat().st_size>1_073_741_824:
        raise InputError("brief-check requires one local encoded file up to 1 GiB")
    mh=file_hash(media);ph=prompt_hash(prompt)
    observations=[]; raw_model_count=0
    if trace is not None:
        tr=_object(trace,"trace")
        allow({"version","media_sha256","prompt_sha256","observations"},tr,"trace")
        if type(tr.get("version")) is not int or tr["version"]!=1 or tr.get("media_sha256")!=mh or tr.get("prompt_sha256")!=ph:
            raise InputError("stale or unrelated evidence: prompt or render digest differs")
        rows=tr.get("observations")
        if not isinstance(rows,list) or len(rows)>1000:raise InputError("trace observations must be an array of up to 1000 entries")
        seen=set();verified={}
        for row in rows:
            r=_object(row,"observation")
            allow({"id","fact","value","source","start","end","coverage","evidence","shot"},r,"observation")
            _valid_id(r,seen);_named(r.get("fact"));_scalar(r.get("value"))
            if not isinstance(r.get("source"),str) or r["source"] not in SOURCES:raise InputError("unknown observation source")
            if "shot" in r:_named(r["shot"])
            start=numeric(r.get("start"),"observation start",0,meta.duration+.02)
            end=numeric(r.get("end",start),"observation end",start,meta.duration+.02)
            if type(r.get("coverage",False)) is not bool or (r.get("coverage") and end<=start):
                raise InputError("coverage requires an explicit nonzero reviewed interval")
            ref=r.get("evidence")
            if ref is None:
                raw_model_count+=1
                continue
            ref=_object(ref,"evidence")
            allow({"path","sha256"},ref,"evidence")
            path=_path(root,ref.get("path"));expected=ref.get("sha256")
            if path not in verified:verified[path]=file_hash(path)
            if expected!=verified[path]:raise InputError("evidence file differs from its recorded digest")
            observations.append({**r,"start":start,"end":end})
    findings=[];mapped=set();seen=set()
    defaults=["reviewer","renderer"]
    for raw in rules:
        r=_object(raw,"rule");id=_valid_id(r,seen);kind=r.get("type")
        if not isinstance(kind,str) or kind not in TYPES:raise InputError("unknown brief rule type")
        fields={
           "media":{"metric","equals","tolerance"},"fact":{"fact","equals","start","end","sources"},
           "absence":{"fact","equals","start","end","sources"},
           "order":{"before","after","min_gap_s","sources"},"continuity":{"fact","min_shots","sources"},
           "text_quality":{"fact","banned_phrases","max_repeats","start","end","sources"},
           "review":{"reason"}}[kind]
        allow({"id","type","clause"}|fields,r,id)
        quote=r.get("clause")
        if not isinstance(quote,str) or not quote.strip() or quote not in prompt:
            raise InputError(f"{id}: cite the exact prompt clause")
        offset=prompt.find(quote)
        mapped.update(range(prompt.count("\n",0,offset),prompt.count("\n",0,offset+len(quote))+1))
        sources=r.get("sources",defaults)
        if not isinstance(sources,list) or not sources or len(sources)>4 or any(not isinstance(x,str) or x not in SOURCES for x in sources):
            raise InputError("sources must be a list of allowed provenance labels")
        relevant=[x for x in observations if x["source"] in sources]
        base={"rule":id,"kind":kind,"clause":quote}
        def emit(status,message,refs=()):
            findings.append({**base,"status":status,"severity":{"pass":None,"fail":"error","inconclusive":"warning"}[status],
                "message":message,"evidence":[{k:x[k] for k in ("id","source","start","end","evidence")} for x in refs[:20]]})
        def match(key,value,lo=0,hi=meta.duration+.02):
            return [x for x in relevant if x["fact"]==key and _same(x["value"],value) and x["start"]<=hi+1e-7 and x["end"]>=lo-1e-7]
        if kind=="media":
            metric=r.get("metric")
            if not isinstance(metric,str) or metric not in METRICS:raise InputError("unknown media metric")
            actual=getattr(meta,metric);expect=_scalar(r.get("equals"))
            if metric=="audio" and type(expect) is not bool:raise InputError("audio equality needs a boolean")
            if metric!="audio" and type(expect) not in (int,float):raise InputError("numeric media rule needs a numeric target")
            tol=numeric(r.get("tolerance",0),"tolerance",0,1000)
            ok=_same(actual,expect) if metric=="audio" else abs(actual-expect)<=tol+1e-9
            emit("pass" if ok else "fail",f"{metric}: measured {actual}; expected {expect} (±{tol}).")
        elif kind=="review":
            reason=r.get("reason")
            if not isinstance(reason,str) or not reason.strip() or len(reason)>256:raise InputError("review requires a concise reason")
            emit("inconclusive",reason)
        elif kind=="order":
            def event(what):
                e=_object(what,"event");allow({"fact","equals"},e,"event")
                return sorted(match(_named(e.get("fact")),_scalar(e.get("equals"))),key=lambda x:x["start"])
            a,b=event(r.get("before")),event(r.get("after"))
            gap=numeric(r.get("min_gap_s",0),"min_gap_s",0,600)
            if len(a)!=1 or len(b)!=1:emit("inconclusive","Order requires one unambiguous observation per event.",a+b)
            else:
                ok=a[0]["end"]+gap<=b[0]["start"]+1e-7
                emit("pass" if ok else "fail","Events appear in order." if ok else "Effect precedes its required cause or the minimum gap is missing.",a+b)
        elif kind=="continuity":
            what=_named(r.get("fact"));n=r.get("min_shots",2)
            if type(n) is not int or not 2<=n<=64:raise InputError("min_shots must be 2–64")
            chosen=[x for x in relevant if x["fact"]==what and "shot" in x]
            if len({x["shot"] for x in chosen})<n:emit("inconclusive","Not enough named shots with approved continuity evidence.",chosen)
            else:
                values=[x["value"] for x in chosen]
                ok=all(_same(v,values[0]) for v in values)
                emit("pass" if ok else "fail","State matches across observed shots." if ok else "The same subject/prop state changes between observed shots.",chosen)
        else:
            key=_named(r.get("fact"))
            lo=numeric(r.get("start",0),"start",0,meta.duration+.02)
            hi=numeric(r.get("end",meta.duration),"end",lo,meta.duration+.02)
            if kind=="text_quality":
                rows=[x for x in relevant if x["fact"]==key and x["start"]<=hi and x["end"]>=lo and isinstance(x["value"],str)]
                phrases=r.get("banned_phrases",[])
                if not isinstance(phrases,list) or len(phrases)>64:raise InputError("banned_phrases must be an array of up to 64 phrases")
                tokens=[_tokens(_scalar(p)) if isinstance(p,str) else "" for p in phrases]
                if any(not t for t in tokens):raise InputError("banned phrases must contain words")
                limit=r.get("max_repeats",1)
                if type(limit) is not int or not 1<=limit<=100:raise InputError("max_repeats must be 1–100")
                groups={}
                for x in rows:
                    phrase=_tokens(x["value"])
                    if phrase:groups.setdefault(phrase,[]).append(x)
                flags=[];reason=[]
                for phrase,rr in groups.items():
                    if any(f" {t} " in f" {phrase} " for t in tokens):
                        flags.extend(rr);reason.append("configured filler phrase")
                    # Adjacent observations of one continuous overlay count as one occurrence.
                    count=0;end=-1.
                    # Sparse positive OCR cannot distinguish two appearances from one long title.
                    episodes=[x for x in rr if x["source"] in {"renderer","reviewer"} and x["end"]>x["start"]]
                    for x in sorted(episodes,key=lambda x:x["start"]):
                        if x["start"]>end+.05:count+=1
                        end=max(end,x["end"])
                    if count>limit:flags.extend(rr);reason.append("repeated overlay")
                if flags:emit("fail","Detected "+", ".join(sorted(set(reason)))+".",flags)
                elif not _covered([x for x in relevant if x["fact"]==key+"-coverage" and _same(x["value"],True)],lo,hi):
                    emit("inconclusive","No flagged phrase in observed overlays; the requested interval is not fully reviewed.",rows)
                else:emit("pass","Reviewed overlays meet configured phrase and repeat rules.",rows)
                continue
            val=_scalar(r.get("equals"));yes=match(key,val,lo,hi)
            no=[x for x in relevant if x["fact"]==key and not _same(x["value"],val) and x["start"]<=hi and x["end"]>=lo]
            if kind=="fact":
                if yes and no:emit("inconclusive","Evidence conflicts; check the marked observations.",yes+no)
                elif yes:emit("pass","Required fact observed.",yes)
                elif no:emit("fail","Evidence contradicts the required fact.",no)
                else:emit("inconclusive","Required fact has no verified evidence.")
            else:
                if yes:emit("fail","Forbidden fact observed.",yes)
                elif _covered([x for x in no if type(x["value"]) is type(val)],lo,hi):
                    emit("pass","Continuous approved evidence covers absence.",no)
                else:emit("inconclusive","Absence requires continuous coverage; an empty observation is not proof.",no)
    unmapped=[k+1 for k,line in enumerate(prompt.split("\n")) if line.strip() and k not in mapped]
    for i in unmapped:
        findings.append({"rule":f"unmapped-line-{i}","kind":"coverage","status":"inconclusive","severity":"warning",
                         "clause":prompt.split("\n")[i-1],"message":"Nonempty prompt line has no mapped test.","evidence":[]})
    code=2 if any(f["status"]=="inconclusive" for f in findings) else 1 if any(f["status"]=="fail" for f in findings) else 0
    return {"schema":1,"decision":("pass","fail","needs_review")[code],"exit_code":code,"prompt_sha256":ph,"media_sha256":mh,
            "unmapped_prompt_lines":unmapped,"unbound_observations":raw_model_count,"findings":findings}


def _covered(rows,lo,hi):
    if hi<=lo:return False
    t=lo
    for x in sorted((r for r in rows if r.get("coverage")),key=lambda r:r["start"]):
        if x["end"]<=t:continue
        if x["start"]>t+1e-5:return False
        t=max(t,x["end"])
        if t>=hi-1e-5:return True
    return False
